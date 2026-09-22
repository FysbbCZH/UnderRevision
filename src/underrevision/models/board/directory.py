"""Board 目录领域模型。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Directory:
    """表示 Board 内一个具有稳定逻辑标识的目录。"""

    dir_id: str
    dir_name: str
    parent_id: str | None
    board_id: str
    creator_id: str


@dataclass(frozen=True, slots=True)
class DirectoryView:
    """表示隐藏内部根目录实现细节后的目录查询结果。"""

    dir_id: str
    dir_name: str
    parent_id: str | None
    board_id: str
    creator_id: str


@dataclass(frozen=True, slots=True)
class DirectoryTreeNode:
    """表示对用户可见的目录树节点；根目录不会进入该模型。"""

    dir_id: str
    dir_name: str
    parent_id: str | None
    board_id: str
    creator_id: str
    children: tuple[DirectoryTreeNode, ...] = ()
