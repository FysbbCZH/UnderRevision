"""Board Item 与活动目录的组合树查询。"""

from __future__ import annotations

from collections.abc import Callable

from underrevision.auth.mock import DEV_USER
from underrevision.board.errors import BoardError, BoardNotFoundError
from underrevision.board.item.service import _to_view
from underrevision.board.ports.unit_of_work import BoardUnitOfWork
from underrevision.models.auth import UserIdentity
from underrevision.models.board.directory import Directory
from underrevision.models.board.item import (
    Item,
    ItemDirectoryTree,
    ItemDirectoryTreeNode,
)
from underrevision.observability.context import trace_scope
from underrevision.observability.ports import EventLogger, safe_record_event


class ItemQueryService:
    """用固定次数查询构建包含 ACTIVE Item 的目录树。"""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], BoardUnitOfWork],
        current_user: UserIdentity = DEV_USER,
        event_logger: EventLogger | None = None,
    ) -> None:
        """注入只读查询事务和当前身份。"""

        self._unit_of_work_factory = unit_of_work_factory
        self._current_user = current_user
        self._event_logger = event_logger

    def get_tree(self, board_id: str) -> ItemDirectoryTree:
        """一次读取目录和 Item 集合后在内存中构建稳定树。"""

        source = {"board_id": board_id}
        with trace_scope():
            self._record("item.tree.started", source)
            try:
                result = self._build_tree(board_id)
            except Exception as error:
                error_code = (
                    error.error_code
                    if isinstance(error, BoardError)
                    else "INTERNAL_ERROR"
                )
                self._record("item.tree.failed", source, error_code)
                raise
            self._record("item.tree.succeeded", result)
            return result

    def _build_tree(self, board_id: str) -> ItemDirectoryTree:
        """在同一事务快照中读取集合，并于内存构造树。"""

        with self._unit_of_work_factory() as unit_of_work:
            board = unit_of_work.boards.get(board_id, self._current_user.user_id)
            if board is None:
                raise BoardNotFoundError("Board 不存在")
            directories = unit_of_work.directories.list_all(
                board_id,
                self._current_user.user_id,
            )
            items = unit_of_work.items.list_active(
                board_id,
                self._current_user.user_id,
            )

        root = next(
            (
                directory
                for directory in directories
                if directory.dir_id == board.root_directory_id
            ),
            None,
        )
        if root is None:
            raise RuntimeError("Board 目录结构缺少活动根目录")
        item_views = {
            item.item_id: _to_view(item, root.dir_id)
            for item in items
        }
        items_by_directory: dict[str, list[Item]] = {}
        for item in items:
            items_by_directory.setdefault(item.directory_id, []).append(item)
        children_by_parent: dict[str, list[Directory]] = {}
        for directory in directories:
            if directory.parent_id is not None:
                children_by_parent.setdefault(directory.parent_id, []).append(directory)

        def build_node(directory: Directory, ancestors: frozenset[str]) -> ItemDirectoryTreeNode:
            """递归构建节点，并显式拒绝损坏的目录环。"""

            if directory.dir_id in ancestors:
                raise RuntimeError("目录结构存在环")
            next_ancestors = ancestors | {directory.dir_id}
            direct_items = tuple(
                item_views[item.item_id]
                for item in items_by_directory.get(directory.dir_id, [])
            )
            children = tuple(
                build_node(child, next_ancestors)
                for child in children_by_parent.get(directory.dir_id, [])
            )
            return ItemDirectoryTreeNode(
                dir_id=directory.dir_id,
                dir_name=directory.dir_name,
                parent_id=(
                    None if directory.parent_id == root.dir_id else directory.parent_id
                ),
                board_id=directory.board_id,
                creator_id=directory.creator_id,
                items=direct_items,
                children=children,
            )

        return ItemDirectoryTree(
            root_items=tuple(
                item_views[item.item_id]
                for item in items_by_directory.get(root.dir_id, [])
            ),
            directories=tuple(
                build_node(directory, frozenset({root.dir_id}))
                for directory in children_by_parent.get(root.dir_id, [])
            ),
        )

    def _record(
        self,
        event_code: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """通过 fail-open 事件端口记录组合查询。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._current_user.user_id,
            domain_model,
            error_code,
        )
