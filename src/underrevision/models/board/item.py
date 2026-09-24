"""Board Item 领域模型。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ItemSourceType(StrEnum):
    """Item 当前支持的来源类型。"""

    SNIP = "SNIP"


class BoardCategory(StrEnum):
    """Item 可归属的 Board 工作类别。"""

    ALL = "ALL"
    REFERENCE = "REFERENCE"
    TEMPLATE = "TEMPLATE"
    DATA = "DATA"
    SOURCE = "SOURCE"
    PRODUCT = "PRODUCT"


class ItemStatus(StrEnum):
    """Item 生命周期状态。"""

    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    REVOKE = "REVOKE"
    DELETE = "DELETE"


@dataclass(frozen=True, slots=True)
class Item:
    """表示 Board 内关联到一个来源实体的逻辑 Item。"""

    item_id: str
    item_name: str
    item_source_type: ItemSourceType
    item_source_id: str
    item_category: tuple[BoardCategory, ...]
    directory_id: str
    board_id: str
    creator_id: str
    status: ItemStatus
    revision: str
    extra_params: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class ItemView:
    """隐藏内部根目录 ID 后的 Item 查询视图。"""

    item_id: str
    item_name: str
    item_source_type: ItemSourceType
    item_source_id: str
    item_category: tuple[BoardCategory, ...]
    directory_id: str | None
    board_id: str
    creator_id: str
    status: ItemStatus
    revision: str
    extra_params: dict[str, object] | None = None


@dataclass(frozen=True, slots=True)
class ItemDirectoryTreeNode:
    """包含直属 Item 和子目录的活动目录节点。"""

    dir_id: str
    dir_name: str
    parent_id: str | None
    board_id: str
    creator_id: str
    items: tuple[ItemView, ...] = ()
    children: tuple[ItemDirectoryTreeNode, ...] = ()


@dataclass(frozen=True, slots=True)
class ItemDirectoryTree:
    """由根级 Item 与可见目录节点构成的 Board Item 树。"""

    root_items: tuple[ItemView, ...]
    directories: tuple[ItemDirectoryTreeNode, ...]
