"""Board Repository 的 SQLite 实现。"""

from underrevision.board.ports.repository import BoardRepository
from underrevision.models.board.board import Board, BoardRecord
from underrevision.models.board.directory import Directory
from underrevision.observability.ports import EventLogger, safe_record_event
from underrevision.persistence.db import DBConnection, DBRow


class SQLiteBoardRepository(BoardRepository):
    """使用当前事务连接持久化 Board 聚合。"""

    def __init__(
        self,
        connection: DBConnection,
        event_logger: EventLogger | None = None,
        user_id: str = "system",
    ) -> None:
        """绑定事务连接和由应用装配的事件端口。"""

        self._connection = connection
        self._event_logger = event_logger
        self._user_id = user_id

    def add(
        self,
        board: Board,
        root_directory: Directory,
        created_at: str,
    ) -> None:
        """依次写入 Board 和根目录，事务由 service 外层控制。"""

        self._connection.execute(
            """
            INSERT INTO boards (
                board_id, board_name, creator_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                board.board_id,
                board.board_name,
                board.creator_id,
                created_at,
                created_at,
            ),
        )
        self._connection.execute(
            """
            INSERT INTO directories (
                directory_id,
                board_id,
                parent_directory_id,
                directory_name,
                creator_id,
                created_at,
                deleted_at
            ) VALUES (?, ?, ?, ?, ?, ?, NULL)
            """,
            (
                root_directory.dir_id,
                root_directory.board_id,
                root_directory.parent_id,
                root_directory.dir_name,
                root_directory.creator_id,
                created_at,
            ),
        )
        self._record(
            "board.persistence.add.succeeded",
            BoardRecord(
                board=board,
                root_directory_id=root_directory.dir_id,
            ),
        )

    def get(self, board_id: str, creator_id: str) -> BoardRecord | None:
        """按 ID 和创建人读取 Board 与根目录。"""

        row = self._connection.execute(
            """
            SELECT b.board_id, b.board_name, b.creator_id,
                   d.directory_id AS root_directory_id
            FROM boards AS b
            JOIN directories AS d
              ON d.board_id = b.board_id
             AND d.parent_directory_id IS NULL
             AND d.deleted_at IS NULL
            WHERE b.board_id = ? AND b.creator_id = ?
            """,
            (board_id, creator_id),
        ).fetchone()
        record = _row_to_record(row)
        self._record(
            "board.persistence.get.succeeded",
            record if record is not None else {"board_id": board_id, "result": None},
        )
        return record

    def list_all(self, creator_id: str) -> list[BoardRecord]:
        """按创建时间倒序、ID 升序返回全部 Board。"""

        rows = self._connection.execute(
            """
            SELECT b.board_id, b.board_name, b.creator_id,
                   d.directory_id AS root_directory_id
            FROM boards AS b
            JOIN directories AS d
              ON d.board_id = b.board_id
             AND d.parent_directory_id IS NULL
             AND d.deleted_at IS NULL
            WHERE b.creator_id = ?
            ORDER BY b.created_at DESC, b.board_id ASC
            """,
            (creator_id,),
        ).fetchall()
        records = [
            record for row in rows if (record := _row_to_record(row)) is not None
        ]
        self._record("board.persistence.list.succeeded", records)
        return records

    def update_name(
        self,
        board_id: str,
        creator_id: str,
        board_name: str,
        updated_at: str,
    ) -> BoardRecord | None:
        """只修改名称与更新时间。"""

        cursor = self._connection.execute(
            """
            UPDATE boards
               SET board_name = ?, updated_at = ?
             WHERE board_id = ? AND creator_id = ?
            """,
            (board_name, updated_at, board_id, creator_id),
        )
        if cursor.rowcount == 0:
            self._record(
                "board.persistence.rename.succeeded",
                {"board_id": board_id, "result": None},
            )
            return None
        record = self.get(board_id, creator_id)
        self._record("board.persistence.rename.succeeded", record)
        return record

    def has_non_root_directories(self, board_id: str) -> bool:
        """检查当前 schema 中能够识别的非根目录内容。"""

        row = self._connection.execute(
            """
            SELECT EXISTS(
                SELECT 1
                  FROM directories
                 WHERE board_id = ? AND parent_directory_id IS NOT NULL
                   AND deleted_at IS NULL
            ) AS has_content
            """,
            (board_id,),
        ).fetchone()
        has_content = row is not None and bool(row["has_content"])
        self._record(
            "board.persistence.content_check.succeeded",
            {"board_id": board_id, "has_content": has_content},
        )
        return has_content

    def delete(self, board_id: str, creator_id: str) -> bool:
        """按外键依赖顺序物理删除已通过空判断的 Board 聚合。"""

        exists = self._connection.execute(
            "SELECT 1 FROM boards WHERE board_id = ? AND creator_id = ?",
            (board_id, creator_id),
        ).fetchone()
        if exists is None:
            self._record(
                "board.persistence.delete.succeeded",
                {"board_id": board_id, "deleted": False},
            )
            return False

        # 仅清理 Board 自身的逻辑资源；全局 Snip 的生命周期由维护任务负责。
        self._connection.execute(
            "DELETE FROM items WHERE board_id = ?",
            (board_id,),
        )
        self._connection.execute(
            "DELETE FROM directories WHERE board_id = ?",
            (board_id,),
        )
        cursor = self._connection.execute(
            "DELETE FROM boards WHERE board_id = ? AND creator_id = ?",
            (board_id, creator_id),
        )
        deleted = cursor.rowcount == 1
        self._record(
            "board.persistence.delete.succeeded",
            {"board_id": board_id, "deleted": deleted},
        )
        return deleted

    def _record(self, event_code: str, domain_model: object) -> None:
        """记录完成的 SQLite 动作，不暴露 SQL 或连接细节。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._user_id,
            domain_model,
        )


def _row_to_record(row: DBRow | None) -> BoardRecord | None:
    """将查询行映射为领域查询结果。"""

    if row is None:
        return None
    return BoardRecord(
        board=Board(
            board_id=row["board_id"],
            board_name=row["board_name"],
            creator_id=row["creator_id"],
        ),
        root_directory_id=row["root_directory_id"],
    )
