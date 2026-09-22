"""Board Repository 及 SQLite Unit of Work。"""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from types import TracebackType

from underrevision.board.models import Board, BoardRecord, Directory
from underrevision.persistence.db import SQLiteDB


class BoardRepository(ABC):
    """Board 聚合持久化操作的抽象接口。"""

    @abstractmethod
    def add(
        self,
        board: Board,
        root_directory: Directory,
        created_at: str,
    ) -> None:
        """新增 Board 与其根目录。"""

    @abstractmethod
    def get(self, board_id: str, creator_id: str) -> BoardRecord | None:
        """读取属于指定用户的 Board。"""

    @abstractmethod
    def list_all(self, creator_id: str) -> list[BoardRecord]:
        """按稳定顺序读取指定用户的全部 Board。"""

    @abstractmethod
    def update_name(
        self,
        board_id: str,
        creator_id: str,
        board_name: str,
        updated_at: str,
    ) -> BoardRecord | None:
        """修改名称并返回最新记录。"""

    @abstractmethod
    def has_non_root_directories(self, board_id: str) -> bool:
        """判断 Board 是否存在根目录之外的目录。"""

    @abstractmethod
    def delete(self, board_id: str, creator_id: str) -> bool:
        """删除 Board 及唯一根目录。"""


class SQLiteBoardRepository(BoardRepository):
    """基于当前事务连接的 SQLite Board Repository。"""

    def __init__(self, connection: sqlite3.Connection) -> None:
        """绑定由 Unit of Work 管理的连接。"""

        self._connection = connection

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
                created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                root_directory.directory_id,
                root_directory.board_id,
                root_directory.parent_directory_id,
                root_directory.directory_name,
                root_directory.creator_id,
                created_at,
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
            WHERE b.board_id = ? AND b.creator_id = ?
            """,
            (board_id, creator_id),
        ).fetchone()
        return _row_to_record(row)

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
            WHERE b.creator_id = ?
            ORDER BY b.created_at DESC, b.board_id ASC
            """,
            (creator_id,),
        ).fetchall()
        return [_row_to_record(row) for row in rows if row is not None]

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
            return None
        return self.get(board_id, creator_id)

    def has_non_root_directories(self, board_id: str) -> bool:
        """检查当前 schema 中能够识别的非根目录内容。"""

        row = self._connection.execute(
            """
            SELECT EXISTS(
                SELECT 1
                  FROM directories
                 WHERE board_id = ? AND parent_directory_id IS NOT NULL
            ) AS has_content
            """,
            (board_id,),
        ).fetchone()
        return bool(row["has_content"])

    def delete(self, board_id: str, creator_id: str) -> bool:
        """删除根目录后删除当前用户的 Board。"""

        exists = self._connection.execute(
            "SELECT 1 FROM boards WHERE board_id = ? AND creator_id = ?",
            (board_id, creator_id),
        ).fetchone()
        if exists is None:
            return False

        self._connection.execute(
            "DELETE FROM directories WHERE board_id = ?",
            (board_id,),
        )
        cursor = self._connection.execute(
            "DELETE FROM boards WHERE board_id = ? AND creator_id = ?",
            (board_id, creator_id),
        )
        return cursor.rowcount == 1


class SQLiteUnitOfWork:
    """让业务 service 显式控制 SQLite 事务生命周期。"""

    def __init__(self, database: SQLiteDB) -> None:
        """保存数据库工厂，连接延迟到进入上下文时创建。"""

        self._database = database
        self._connection: sqlite3.Connection | None = None
        self.boards: BoardRepository
        self._committed = False

    def __enter__(self) -> SQLiteUnitOfWork:
        """开启写事务并构造当前事务的 Repository。"""

        self._connection = self._database.connect()
        self._connection.execute("BEGIN")
        self.boards = SQLiteBoardRepository(self._connection)
        self._committed = False
        return self

    def commit(self) -> None:
        """提交当前事务。"""

        connection = self._require_connection()
        connection.commit()
        self._committed = True

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """异常或未显式提交时回滚，最后关闭连接。"""

        del exc_value, traceback
        connection = self._require_connection()
        try:
            if exc_type is not None or not self._committed:
                connection.rollback()
        finally:
            connection.close()
            self._connection = None

    def _require_connection(self) -> sqlite3.Connection:
        """取得活动连接，防止上下文外误用。"""

        if self._connection is None:
            raise RuntimeError("Unit of Work 尚未进入事务上下文")
        return self._connection


def _row_to_record(row: sqlite3.Row | None) -> BoardRecord | None:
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
