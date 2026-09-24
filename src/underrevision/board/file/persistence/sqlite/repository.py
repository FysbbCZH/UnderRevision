"""Snip Repository 的 SQLite 实现。"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from underrevision.board.file.ports.repository import (
    SnipObjectKeyConflictError,
    SnipRepository,
)
from underrevision.models.board.snip import (
    Snip,
    SnipSource,
    SnipStatus,
    SnipType,
)
from underrevision.observability.ports import EventLogger, safe_record_event
from underrevision.persistence.db import DBConnection, DBRow


class SQLiteSnipRepository(SnipRepository):
    """在 Unit of Work 内持久化全局 Snip。"""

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

    def add(self, snip: Snip) -> None:
        """插入一条 Snip 记录。"""

        try:
            self._connection.execute(
                """
                INSERT INTO snips (
                    snip_id, type, source, finger_print, name,
                    size, object_key, status, update_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snip.snip_id,
                    snip.type.value,
                    snip.source.value,
                    snip.finger_print,
                    snip.name,
                    snip.size,
                    snip.object_key,
                    snip.status.value,
                    _format_timestamp(snip.update_at),
                ),
            )
        except sqlite3.IntegrityError as error:
            if "snips.object_key" in str(error):
                raise SnipObjectKeyConflictError("object key 并发冲突") from error
            raise
        self._record("snip.persistence.add.succeeded", snip)

    def get(
        self,
        snip_id: str,
        include_deleted: bool = False,
    ) -> Snip | None:
        """按全局 ID 读取 Snip。"""

        deleted_filter = "" if include_deleted else "AND status <> 'DELETE'"
        row = self._connection.execute(
            f"""
            SELECT * FROM snips
             WHERE snip_id = ?
               {deleted_filter}
            """,
            (snip_id,),
        ).fetchone()
        return _row_to_snip(row)

    def get_by_object_identity(
        self,
        object_key: str,
        finger_print: str,
    ) -> Snip | None:
        """按稳定对象身份读取可复用 Snip。"""

        row = self._connection.execute(
            """
            SELECT * FROM snips
             WHERE object_key = ? AND finger_print = ? AND status <> 'DELETE'
            """,
            (object_key, finger_print),
        ).fetchone()
        return _row_to_snip(row)

    def get_by_object_key(self, object_key: str) -> Snip | None:
        """读取 object key 对应的唯一非 DELETE Snip。"""

        row = self._connection.execute(
            """
            SELECT * FROM snips
             WHERE object_key = ? AND status <> 'DELETE'
            """,
            (object_key,),
        ).fetchone()
        return _row_to_snip(row)

    def transition(
        self,
        snip_id: str,
        expected_statuses: tuple[SnipStatus, ...],
        new_status: SnipStatus,
        update_at: str,
    ) -> bool:
        """使用状态条件避免并发迁移覆盖。"""

        if not expected_statuses:
            return False
        placeholders = ", ".join("?" for _ in expected_statuses)
        cursor = self._connection.execute(
            f"""
            UPDATE snips
               SET status = ?, update_at = ?
             WHERE snip_id = ?
               AND status IN ({placeholders})
            """,
            (
                new_status.value,
                update_at,
                snip_id,
                *(status.value for status in expected_statuses),
            ),
        )
        return cursor.rowcount == 1

    def transition_before(
        self,
        snip_id: str,
        expected_status: SnipStatus,
        new_status: SnipStatus,
        before: str,
        update_at: str,
    ) -> bool:
        """以状态和旧时间戳双重条件保护清理迁移。"""

        cursor = self._connection.execute(
            """
            UPDATE snips
               SET status = ?, update_at = ?
             WHERE snip_id = ?
               AND status = ? AND update_at <= ?
            """,
            (
                new_status.value,
                update_at,
                snip_id,
                expected_status.value,
                before,
            ),
        )
        return cursor.rowcount == 1

    def list_status_before(
        self,
        status: SnipStatus,
        before: str,
        limit: int,
    ) -> list[Snip]:
        """按更新时间和 ID 稳定返回清理候选。"""

        rows = self._connection.execute(
            """
            SELECT * FROM snips
             WHERE status = ? AND update_at <= ?
             ORDER BY update_at ASC, snip_id ASC
             LIMIT ?
            """,
            (status.value, before, limit),
        ).fetchall()
        return [snip for row in rows if (snip := _row_to_snip(row)) is not None]

    def has_active_item_references(self, snip_id: str) -> bool:
        """检查 Snip 是否仍被 ACTIVE Item 引用。"""

        row = self._connection.execute(
            """
            SELECT EXISTS(
                SELECT 1 FROM items
                 WHERE item_source_id = ? AND status = 'ACTIVE'
            ) AS has_reference
            """,
            (snip_id,),
        ).fetchone()
        return row is not None and bool(row["has_reference"])

    def _record(self, event_code: str, domain_model: object) -> None:
        """记录 SQLite Snip 动作。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._user_id,
            domain_model,
        )


def _row_to_snip(row: DBRow | None) -> Snip | None:
    """把 SQLite 行映射为 Snip。"""

    if row is None:
        return None
    return Snip(
        snip_id=row["snip_id"],
        type=SnipType(row["type"]),
        source=SnipSource(row["source"]),
        finger_print=row["finger_print"],
        name=row["name"],
        size=int(row["size"]),
        object_key=row["object_key"],
        status=SnipStatus(row["status"]),
        update_at=datetime.fromisoformat(row["update_at"]),
    )


def _format_timestamp(value: datetime) -> str:
    """把 datetime 序列化为 ISO 8601。"""

    return value.isoformat()
