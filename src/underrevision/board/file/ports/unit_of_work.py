"""文件领域所需的最小事务端口。"""

from __future__ import annotations

from typing import Protocol, Self

from underrevision.board.file.ports.repository import SnipRepository


class FileUnitOfWork(Protocol):
    """隔离 FileService 与 Board 聚合其余 Repository。"""

    snips: SnipRepository

    def __enter__(self) -> Self:
        """进入事务上下文。"""

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        """离开事务上下文并按执行结果提交或回滚。"""

    def commit(self) -> None:
        """提交当前事务。"""
