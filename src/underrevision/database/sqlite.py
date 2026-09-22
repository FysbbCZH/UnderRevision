"""SQLite 数据库连接适配器。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from underrevision.persistence.db import DBBase


class SQLiteDB(DBBase):
    """创建启用外键与显式事务的 SQLite 连接。"""

    def __init__(self, database_path: Path, busy_timeout_ms: int = 5_000) -> None:
        """保存数据库路径与锁等待时间。"""

        self._database_path = database_path
        self._busy_timeout_ms = busy_timeout_ms

    @property
    def database_path(self) -> Path:
        """返回数据库文件路径。"""

        return self._database_path

    def connect(self) -> sqlite3.Connection:
        """建立由调用方负责关闭的 SQLite 连接。"""

        connection = sqlite3.connect(
            self._database_path,
            isolation_level=None,
            check_same_thread=False,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        return connection
