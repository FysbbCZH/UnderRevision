"""Directory 持久化端口。"""

from abc import ABC, abstractmethod

from underrevision.models.board.directory import Directory


class DirectoryRepository(ABC):
    """定义 Directory service 所需的最小数据交互能力。"""

    @abstractmethod
    def add(self, directory: Directory, created_at: str) -> None:
        """新增一个非根目录。"""

    @abstractmethod
    def get(
        self,
        board_id: str,
        creator_id: str,
        dir_id: str,
    ) -> Directory | None:
        """读取当前用户指定 Board 中的目录。"""

    @abstractmethod
    def get_root(self, board_id: str, creator_id: str) -> Directory | None:
        """读取当前用户指定 Board 的内部根目录。"""

    @abstractmethod
    def list_all(self, board_id: str, creator_id: str) -> list[Directory]:
        """按稳定顺序读取 Board 内全部目录，包括根目录。"""

    @abstractmethod
    def update(
        self,
        board_id: str,
        creator_id: str,
        dir_id: str,
        dir_name: str,
        parent_id: str,
    ) -> Directory | None:
        """原子更新非根目录名称与父目录并返回最新记录。"""

    @abstractmethod
    def delete(
        self,
        board_id: str,
        creator_id: str,
        dir_id: str,
        deleted_at: str | None = None,
    ) -> bool:
        """递归标记目录墓碑；不存在或不可见时返回 False。"""
