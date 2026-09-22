"""数据库连接、schema 初始化与事务边界。"""

from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS boards (
    board_id TEXT PRIMARY KEY,
    board_name TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS directories (
    directory_id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    parent_directory_id TEXT NULL,
    directory_name TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (board_id) REFERENCES boards(board_id) ON DELETE CASCADE,
    FOREIGN KEY (parent_directory_id)
        REFERENCES directories(directory_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_directories_board_root
ON directories(board_id)
WHERE parent_directory_id IS NULL;

CREATE INDEX IF NOT EXISTS ix_boards_creator_created
ON boards(creator_id, created_at DESC, board_id ASC);
"""


class DBBase(ABC):
    """数据库连接与初始化能力的统一抽象。"""

    @abstractmethod
    def connect(self) -> sqlite3.Connection:
        """创建一个由调用方负责关闭的数据库连接。"""

    @abstractmethod
    def initialize_schema(self) -> None:
        """幂等地初始化当前应用需要的 schema。"""


class SQLiteDB(DBBase):
    """SQLite 数据库连接实现。"""

    def __init__(self, database_path: Path, busy_timeout_ms: int = 5_000) -> None:
        """保存数据库路径与锁等待时间。"""

        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    @property
    def database_path(self) -> Path:
        """返回数据库文件路径。"""

        return self._database_path

    def connect(self) -> sqlite3.Connection:
        """建立启用外键和显式事务的 SQLite 连接。"""

        connection = sqlite3.connect(
            self._database_path,
            isolation_level=None,
            check_same_thread=False,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        return connection

    def initialize_schema(self) -> None:
        """创建 Board 与目录表以及必要索引。"""

        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self.connect()
        try:
            connection.executescript(SCHEMA_SQL)
        finally:
            connection.close()

