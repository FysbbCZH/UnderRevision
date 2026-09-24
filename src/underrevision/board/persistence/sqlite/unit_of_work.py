"""Board 事务端口的 SQLite 实现。"""

from __future__ import annotations

from types import TracebackType

from underrevision.board.directory.persistence.sqlite.repository import (
    SQLiteDirectoryRepository,
)
from underrevision.board.directory.ports.repository import DirectoryRepository
from underrevision.board.file.persistence.sqlite.repository import SQLiteSnipRepository
from underrevision.board.file.ports.repository import SnipRepository
from underrevision.board.item.persistence.sqlite.repository import SQLiteItemRepository
from underrevision.board.item.ports.repository import ItemRepository
from underrevision.board.persistence.sqlite.repository import SQLiteBoardRepository
from underrevision.board.ports.repository import BoardRepository
from underrevision.observability.ports import EventLogger
from underrevision.persistence.db import DBBase, DBConnection


class SQLiteUnitOfWork:
    """让 Board service 显式控制 SQLite 事务生命周期。"""

    def __init__(
        self,
        database: DBBase,
        event_logger: EventLogger | None = None,
        user_id: str = "system",
        transaction_mode: str = "DEFERRED",
    ) -> None:
        """保存数据库与日志依赖，连接延迟到进入上下文时创建。"""

        self._database = database
        self._event_logger = event_logger
        self._user_id = user_id
        if transaction_mode not in {"DEFERRED", "IMMEDIATE"}:
            raise ValueError("SQLite 事务模式必须是 DEFERRED 或 IMMEDIATE")
        self._transaction_mode = transaction_mode
        self._connection: DBConnection | None = None
        self.boards: BoardRepository
        self.directories: DirectoryRepository
        self.items: ItemRepository
        self.snips: SnipRepository
        self._committed = False

    def __enter__(self) -> SQLiteUnitOfWork:
        """开启写事务并构造当前事务的 Repository。"""

        self._connection = self._database.connect()
        self._connection.execute(f"BEGIN {self._transaction_mode}")
        self.boards = SQLiteBoardRepository(
            self._connection,
            self._event_logger,
            self._user_id,
        )
        self.directories = SQLiteDirectoryRepository(
            self._connection,
            self._event_logger,
            self._user_id,
        )
        self.items = SQLiteItemRepository(
            self._connection,
            self._event_logger,
            self._user_id,
        )
        self.snips = SQLiteSnipRepository(
            self._connection,
            self._event_logger,
            self._user_id,
        )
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

    def _require_connection(self) -> DBConnection:
        """取得活动连接，防止上下文外误用。"""

        if self._connection is None:
            raise RuntimeError("Unit of Work 尚未进入事务上下文")
        return self._connection
