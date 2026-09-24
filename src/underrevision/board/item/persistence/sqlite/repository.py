"""Item Repository 的 SQLite 实现。"""

from __future__ import annotations

import json

from underrevision.board.item.ports.repository import ItemRepository
from underrevision.models.board.item import (
    BoardCategory,
    Item,
    ItemSourceType,
    ItemStatus,
)
from underrevision.observability.ports import EventLogger, safe_record_event
from underrevision.persistence.db import DBConnection, DBRow


ITEM_SELECT = """
SELECT i.item_id, i.item_name, i.item_source_type, i.item_source_id,
       i.directory_id, i.board_id, i.creator_id, i.status, i.revision,
       i.extra_params,
       GROUP_CONCAT(ic.category) AS categories
  FROM items AS i
  JOIN boards AS b ON b.board_id = i.board_id
  JOIN directories AS d
    ON d.directory_id = i.directory_id AND d.deleted_at IS NULL
  LEFT JOIN item_categories AS ic ON ic.item_id = i.item_id
"""


class SQLiteItemRepository(ItemRepository):
    """在 Board Unit of Work 连接内持久化 Item。"""

    def __init__(
        self,
        connection: DBConnection,
        event_logger: EventLogger | None = None,
        user_id: str = "system",
    ) -> None:
        """绑定事务连接和日志端口。"""

        self._connection = connection
        self._event_logger = event_logger
        self._user_id = user_id

    def add(self, item: Item, created_at: str) -> None:
        """插入 Item 主记录和去重后的分类。"""

        self._connection.execute(
            """
            INSERT INTO items (
                item_id, item_name, item_source_type, item_source_id,
                directory_id, board_id, creator_id, status, revision,
                extra_params, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                item.item_id,
                item.item_name,
                item.item_source_type.value,
                item.item_source_id,
                item.directory_id,
                item.board_id,
                item.creator_id,
                item.status.value,
                item.revision,
                _dump_extra(item.extra_params),
                created_at,
                created_at,
            ),
        )
        self.replace_categories(item.item_id, item.item_category)
        self._record("item.persistence.add.succeeded", item)

    def get_active(
        self,
        board_id: str,
        creator_id: str,
        item_id: str,
    ) -> Item | None:
        """按 Board 和创建人读取 ACTIVE Item。"""

        row = self._connection.execute(
            ITEM_SELECT
            + """
            WHERE i.board_id = ? AND b.creator_id = ?
              AND i.item_id = ? AND i.status = 'ACTIVE'
            GROUP BY i.item_id
            """,
            (board_id, creator_id, item_id),
        ).fetchone()
        return _row_to_item(row)

    def list_active(self, board_id: str, creator_id: str) -> list[Item]:
        """单次查询读取全部 ACTIVE Item 和分类。"""

        rows = self._connection.execute(
            ITEM_SELECT
            + """
            WHERE i.board_id = ? AND b.creator_id = ?
              AND i.status = 'ACTIVE'
            GROUP BY i.item_id
            ORDER BY i.item_name ASC, i.item_id ASC
            """,
            (board_id, creator_id),
        ).fetchall()
        return [item for row in rows if (item := _row_to_item(row)) is not None]

    def update_active(
        self,
        item: Item,
        expected_revision: str,
        updated_at: str,
    ) -> Item | None:
        """按旧 revision 更新 ACTIVE Item，失败时不改分类。"""

        cursor = self._connection.execute(
            """
            UPDATE items
               SET item_name = ?, directory_id = ?, revision = ?,
                   extra_params = ?, updated_at = ?
             WHERE item_id = ? AND board_id = ? AND creator_id = ?
               AND status = 'ACTIVE' AND revision = ?
            """,
            (
                item.item_name,
                item.directory_id,
                item.revision,
                _dump_extra(item.extra_params),
                updated_at,
                item.item_id,
                item.board_id,
                item.creator_id,
                expected_revision,
            ),
        )
        if cursor.rowcount == 0:
            return None
        self.replace_categories(item.item_id, item.item_category)
        return self.get_active(item.board_id, item.creator_id, item.item_id)

    def mark_deleted(
        self,
        board_id: str,
        creator_id: str,
        item_id: str,
        expected_revision: str,
        new_revision: str,
        updated_at: str,
    ) -> bool:
        """按 revision 永久逻辑删除 ACTIVE Item。"""

        cursor = self._connection.execute(
            """
            UPDATE items
               SET status = 'DELETE', revision = ?, updated_at = ?
             WHERE item_id = ? AND board_id = ? AND creator_id = ?
               AND status = 'ACTIVE' AND revision = ?
            """,
            (
                new_revision,
                updated_at,
                item_id,
                board_id,
                creator_id,
                expected_revision,
            ),
        )
        return cursor.rowcount == 1

    def mark_directories_deleted(
        self,
        board_id: str,
        creator_id: str,
        directory_ids: tuple[str, ...],
        new_revision: str,
        updated_at: str,
    ) -> int:
        """批量标记目录子树内的 ACTIVE Item。"""

        if not directory_ids:
            return 0
        placeholders = ", ".join("?" for _ in directory_ids)
        cursor = self._connection.execute(
            f"""
            UPDATE items
               SET status = 'DELETE', revision = ?, updated_at = ?
             WHERE board_id = ? AND creator_id = ? AND status = 'ACTIVE'
               AND directory_id IN ({placeholders})
            """,
            (new_revision, updated_at, board_id, creator_id, *directory_ids),
        )
        return cursor.rowcount

    def replace_categories(
        self,
        item_id: str,
        categories: tuple[BoardCategory, ...],
    ) -> None:
        """在当前事务内替换 Item 分类。"""

        self._connection.execute(
            "DELETE FROM item_categories WHERE item_id = ?",
            (item_id,),
        )
        for category in categories:
            self._connection.execute(
                "INSERT INTO item_categories (item_id, category) VALUES (?, ?)",
                (item_id, category.value),
            )

    def _record(self, event_code: str, domain_model: object) -> None:
        """记录 SQLite Item 动作。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._user_id,
            domain_model,
        )


def _row_to_item(row: DBRow | None) -> Item | None:
    """把聚合查询行映射为 Item。"""

    if row is None:
        return None
    raw_categories = row["categories"] or ""
    categories = tuple(
        sorted(
            (BoardCategory(value) for value in raw_categories.split(",") if value),
            key=lambda category: category.value,
        )
    )
    return Item(
        item_id=row["item_id"],
        item_name=row["item_name"],
        item_source_type=ItemSourceType(row["item_source_type"]),
        item_source_id=row["item_source_id"],
        item_category=categories,
        directory_id=row["directory_id"],
        board_id=row["board_id"],
        creator_id=row["creator_id"],
        status=ItemStatus(row["status"]),
        revision=row["revision"],
        extra_params=_load_extra(row["extra_params"]),
    )


def _dump_extra(value: dict[str, object] | None) -> str | None:
    """稳定序列化可选扩展字段。"""

    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _load_extra(value: object) -> dict[str, object] | None:
    """反序列化 SQLite 中的扩展 JSON。"""

    if value is None:
        return None
    loaded = json.loads(str(value))
    if not isinstance(loaded, dict):
        raise ValueError("Item extra_params 必须是 JSON 对象")
    return loaded
