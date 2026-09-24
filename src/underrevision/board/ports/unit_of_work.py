"""Board 业务事务端口。"""

from __future__ import annotations

from typing import Protocol, Self

from underrevision.board.directory.ports.repository import DirectoryRepository
from underrevision.board.file.ports.repository import SnipRepository
from underrevision.board.item.ports.repository import ItemRepository
from underrevision.board.ports.repository import BoardRepository


class BoardUnitOfWork(Protocol):
    """定义 Board service 使用的最小事务能力。"""

    boards: BoardRepository
    directories: DirectoryRepository
    items: ItemRepository
    snips: SnipRepository

    def __enter__(self) -> Self:
        """进入事务上下文。"""

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        """离开事务上下文并按执行状态提交或回滚。"""

    def commit(self) -> None:
        """提交当前事务。"""
