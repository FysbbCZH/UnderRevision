"""数据库提供者需要实现的最小公共契约。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any, Protocol


class DBRow(Protocol):
    """提供按列名或位置读取字段的数据库行。"""

    def __getitem__(self, key: str | int) -> Any:
        """读取指定列。"""


class DBCursor(Protocol):
    """Repository 使用的最小游标契约。"""

    rowcount: int

    def fetchone(self) -> DBRow | None:
        """读取下一行。"""

    def fetchall(self) -> Sequence[DBRow]:
        """读取全部剩余行。"""


class DBConnection(Protocol):
    """业务数据库适配器使用的最小连接与事务契约。"""

    def execute(
        self,
        sql: str,
        parameters: Sequence[object] = (),
    ) -> DBCursor:
        """执行单条语句。"""

    def executescript(self, sql_script: str) -> None:
        """执行由具体数据库适配器管理的脚本。"""

    def commit(self) -> None:
        """提交当前事务。"""

    def rollback(self) -> None:
        """回滚当前事务。"""

    def close(self) -> None:
        """关闭连接。"""


class DBBase(ABC):
    """所有数据库提供者必须实现的连接工厂。"""

    @abstractmethod
    def connect(self) -> DBConnection:
        """创建一个由调用方负责关闭的数据库连接。"""
