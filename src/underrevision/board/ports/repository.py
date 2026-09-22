"""Board 聚合的持久化端口。"""

from abc import ABC, abstractmethod

from underrevision.models.board.board import Board, BoardRecord
from underrevision.models.board.directory import Directory


class BoardRepository(ABC):
    """定义 Board service 所需的持久化能力。"""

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
