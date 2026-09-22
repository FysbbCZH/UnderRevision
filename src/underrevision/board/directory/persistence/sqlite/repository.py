"""Directory Repository 的 SQLite 实现。"""

import sqlite3

from underrevision.board.directory.errors import DirectoryNameConflictError
from underrevision.board.directory.ports.repository import DirectoryRepository
from underrevision.models.board.directory import Directory
from underrevision.observability.ports import EventLogger, safe_record_event
from underrevision.persistence.db import DBConnection, DBRow


class SQLiteDirectoryRepository(DirectoryRepository):
    """使用当前 Board 事务连接持久化目录。"""

    def __init__(
        self,
        connection: DBConnection,
        event_logger: EventLogger | None = None,
        user_id: str = "system",
    ) -> None:
        """绑定事务连接和应用装配的事件端口。"""

        self._connection = connection
        self._event_logger = event_logger
        self._user_id = user_id

    def add(self, directory: Directory, created_at: str) -> None:
        """插入目录，并把并发同名冲突转换为稳定领域错误。"""

        try:
            self._connection.execute(
                """
                INSERT INTO directories (
                    directory_id, board_id, parent_directory_id,
                    directory_name, creator_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    directory.dir_id,
                    directory.board_id,
                    directory.parent_id,
                    directory.dir_name,
                    directory.creator_id,
                    created_at,
                ),
            )
        except sqlite3.IntegrityError as error:
            if _is_sibling_name_conflict(error):
                raise DirectoryNameConflictError("同级目录名称不能重复") from error
            raise
        self._record("directory.persistence.add.succeeded", directory)

    def get(
        self,
        board_id: str,
        creator_id: str,
        dir_id: str,
    ) -> Directory | None:
        """按 Board、创建人和目录 ID 读取目录。"""

        row = self._connection.execute(
            """
            SELECT d.directory_id, d.directory_name, d.parent_directory_id,
                   d.board_id, d.creator_id
            FROM directories AS d
            JOIN boards AS b ON b.board_id = d.board_id
            WHERE d.board_id = ? AND d.directory_id = ? AND b.creator_id = ?
            """,
            (board_id, dir_id, creator_id),
        ).fetchone()
        directory = _row_to_directory(row)
        self._record(
            "directory.persistence.get.succeeded",
            directory if directory is not None else {"dir_id": dir_id, "result": None},
        )
        return directory

    def get_root(self, board_id: str, creator_id: str) -> Directory | None:
        """读取 Board 唯一的内部根目录。"""

        row = self._connection.execute(
            """
            SELECT d.directory_id, d.directory_name, d.parent_directory_id,
                   d.board_id, d.creator_id
            FROM directories AS d
            JOIN boards AS b ON b.board_id = d.board_id
            WHERE d.board_id = ? AND d.parent_directory_id IS NULL
              AND b.creator_id = ?
            """,
            (board_id, creator_id),
        ).fetchone()
        return _row_to_directory(row)

    def list_all(self, board_id: str, creator_id: str) -> list[Directory]:
        """按名称和 ID 稳定读取 Board 内全部目录。"""

        rows = self._connection.execute(
            """
            SELECT d.directory_id, d.directory_name, d.parent_directory_id,
                   d.board_id, d.creator_id
            FROM directories AS d
            JOIN boards AS b ON b.board_id = d.board_id
            WHERE d.board_id = ? AND b.creator_id = ?
            ORDER BY d.directory_name ASC, d.directory_id ASC
            """,
            (board_id, creator_id),
        ).fetchall()
        directories = [
            directory
            for row in rows
            if (directory := _row_to_directory(row)) is not None
        ]
        self._record("directory.persistence.list.succeeded", directories)
        return directories

    def update(
        self,
        board_id: str,
        creator_id: str,
        dir_id: str,
        dir_name: str,
        parent_id: str,
    ) -> Directory | None:
        """同时更新目录名称和父目录。"""

        try:
            cursor = self._connection.execute(
                """
                UPDATE directories
                SET directory_name = ?, parent_directory_id = ?
                WHERE directory_id = ? AND board_id = ?
                  AND parent_directory_id IS NOT NULL
                  AND EXISTS (
                      SELECT 1 FROM boards
                      WHERE board_id = ? AND creator_id = ?
                  )
                """,
                (dir_name, parent_id, dir_id, board_id, board_id, creator_id),
            )
        except sqlite3.IntegrityError as error:
            if _is_sibling_name_conflict(error):
                raise DirectoryNameConflictError("同级目录名称不能重复") from error
            raise
        if cursor.rowcount == 0:
            return None
        updated = self.get(board_id, creator_id, dir_id)
        self._record("directory.persistence.update.succeeded", updated)
        return updated

    def delete(self, board_id: str, creator_id: str, dir_id: str) -> bool:
        """删除可见的非根目录，后代由 SQLite 外键级联。"""

        cursor = self._connection.execute(
            """
            DELETE FROM directories
            WHERE directory_id = ? AND board_id = ?
              AND parent_directory_id IS NOT NULL
              AND EXISTS (
                  SELECT 1 FROM boards
                  WHERE board_id = ? AND creator_id = ?
              )
            """,
            (dir_id, board_id, board_id, creator_id),
        )
        deleted = cursor.rowcount == 1
        self._record(
            "directory.persistence.delete.succeeded",
            {"dir_id": dir_id, "deleted": deleted},
        )
        return deleted

    def _record(self, event_code: str, domain_model: object) -> None:
        """记录完成的 SQLite 目录动作。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._user_id,
            domain_model,
        )


def _row_to_directory(row: DBRow | None) -> Directory | None:
    """将 SQLite 行映射为 Directory 领域模型。"""

    if row is None:
        return None
    return Directory(
        dir_id=row["directory_id"],
        dir_name=row["directory_name"],
        parent_id=row["parent_directory_id"],
        board_id=row["board_id"],
        creator_id=row["creator_id"],
    )


def _is_sibling_name_conflict(error: sqlite3.IntegrityError) -> bool:
    """识别同级目录唯一索引产生的约束异常。"""

    return "directories.board_id, directories.parent_directory_id" in str(error)
