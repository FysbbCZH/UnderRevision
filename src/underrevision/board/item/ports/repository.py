"""Item 持久化端口。"""

from abc import ABC, abstractmethod

from underrevision.models.board.item import BoardCategory, Item


class ItemRepository(ABC):
    """定义 Item service 和组合查询需要的数据能力。"""

    @abstractmethod
    def add(self, item: Item, created_at: str) -> None:
        """新增 Item 及分类。"""

    @abstractmethod
    def get_active(
        self,
        board_id: str,
        creator_id: str,
        item_id: str,
    ) -> Item | None:
        """读取一个 ACTIVE Item。"""

    @abstractmethod
    def list_active(self, board_id: str, creator_id: str) -> list[Item]:
        """批量读取 Board 内全部 ACTIVE Item。"""

    @abstractmethod
    def update_active(
        self,
        item: Item,
        expected_revision: str,
        updated_at: str,
    ) -> Item | None:
        """按 revision 条件更新 ACTIVE Item 及分类。"""

    @abstractmethod
    def mark_deleted(
        self,
        board_id: str,
        creator_id: str,
        item_id: str,
        expected_revision: str,
        new_revision: str,
        updated_at: str,
    ) -> bool:
        """按 revision 把 ACTIVE Item 标记为 DELETE。"""

    @abstractmethod
    def mark_directories_deleted(
        self,
        board_id: str,
        creator_id: str,
        directory_ids: tuple[str, ...],
        new_revision: str,
        updated_at: str,
    ) -> int:
        """把指定目录内全部 ACTIVE Item 标记为 DELETE。"""

    @abstractmethod
    def replace_categories(
        self,
        item_id: str,
        categories: tuple[BoardCategory, ...],
    ) -> None:
        """替换 Item 的完整分类集合。"""
