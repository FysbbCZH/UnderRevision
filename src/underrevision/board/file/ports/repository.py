"""Snip 持久化端口。"""

from abc import ABC, abstractmethod

from underrevision.models.board.snip import Snip, SnipStatus


class SnipObjectKeyConflictError(Exception):
    """同一个 object key 已存在另一条非 DELETE Snip。"""


class SnipRepository(ABC):
    """定义文件服务和清理器需要的 Snip 数据能力。"""

    @abstractmethod
    def add(self, snip: Snip) -> None:
        """新增 Snip。"""

    @abstractmethod
    def get(
        self,
        snip_id: str,
        include_deleted: bool = False,
    ) -> Snip | None:
        """按全局 ID 读取 Snip。"""

    @abstractmethod
    def get_by_object_identity(
        self,
        object_key: str,
        finger_print: str,
    ) -> Snip | None:
        """按 object key 和指纹读取非 DELETE Snip。"""

    @abstractmethod
    def get_by_object_key(self, object_key: str) -> Snip | None:
        """按 object key 读取非 DELETE Snip，用于识别不变量冲突。"""

    @abstractmethod
    def transition(
        self,
        snip_id: str,
        expected_statuses: tuple[SnipStatus, ...],
        new_status: SnipStatus,
        update_at: str,
    ) -> bool:
        """按当前状态条件迁移 Snip。"""

    @abstractmethod
    def transition_before(
        self,
        snip_id: str,
        expected_status: SnipStatus,
        new_status: SnipStatus,
        before: str,
        update_at: str,
    ) -> bool:
        """仅在状态和更新时间均匹配时迁移 Snip。"""

    @abstractmethod
    def list_status_before(
        self,
        status: SnipStatus,
        before: str,
        limit: int,
    ) -> list[Snip]:
        """列出指定状态且更新时间早于阈值的 Snip。"""

    @abstractmethod
    def has_active_item_references(self, snip_id: str) -> bool:
        """判断 Snip 是否仍被 ACTIVE Item 引用。"""
