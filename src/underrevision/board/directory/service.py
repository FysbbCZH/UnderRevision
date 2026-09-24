"""Board Directory 的业务编排与树不变量。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from underrevision.auth.mock import DEV_USER
from underrevision.board.directory.errors import (
    DirectoryCycleError,
    DirectoryDepthExceededError,
    DirectoryError,
    DirectoryNameConflictError,
    DirectoryNotFoundError,
    InvalidDirectoryRequestError,
)
from underrevision.board.ports.unit_of_work import BoardUnitOfWork
from underrevision.board.errors import BoardError, BoardNotFoundError
from underrevision.models.auth import UserIdentity
from underrevision.models.board.directory import (
    Directory,
    DirectoryTreeNode,
    DirectoryView,
)
from underrevision.observability.context import trace_scope
from underrevision.observability.ports import EventLogger, safe_record_event


MIN_DIRECTORY_NAME_LENGTH = 1
MAX_DIRECTORY_NAME_LENGTH = 200
_UNSET = object()


class DirectoryService:
    """实现 Board 内目录的创建、查询、修改、移动和递归删除。"""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], BoardUnitOfWork],
        max_directory_depth: int,
        current_user: UserIdentity = DEV_USER,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
        event_logger: EventLogger | None = None,
        mutation_unit_of_work_factory: Callable[[], BoardUnitOfWork] | None = None,
        revision_factory: Callable[[], str] | None = None,
    ) -> None:
        """注入事务、深度上限、身份以及可测试基础能力。"""

        if max_directory_depth < 1:
            raise ValueError("max_directory_depth 必须大于等于 1")
        self._unit_of_work_factory = unit_of_work_factory
        self._mutation_unit_of_work_factory = (
            mutation_unit_of_work_factory or unit_of_work_factory
        )
        self._max_directory_depth = max_directory_depth
        self._current_user = current_user
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._revision_factory = revision_factory or (lambda: str(uuid4()))
        self._event_logger = event_logger

    def create_directory(
        self,
        board_id: str,
        dir_name: str,
        parent_id: str | None = None,
    ) -> DirectoryView:
        """在指定父目录下创建目录；未指定父目录时使用内部根目录。"""

        source = {"board_id": board_id, "dir_name": dir_name, "parent_id": parent_id}
        with trace_scope():
            self._record("directory.create.started", source)
            try:
                normalized_name = _normalize_directory_name(dir_name)
                with self._mutation_unit_of_work_factory() as unit_of_work:
                    directories, root = self._load_board_state(unit_of_work, board_id)
                    parent = self._resolve_parent(directories, root, parent_id)
                    _ensure_unique_name(directories, parent.dir_id, normalized_name)
                    if _directory_depth(parent, directories) + 1 > self._max_directory_depth:
                        raise DirectoryDepthExceededError("目录层级超过最大深度")
                    directory = Directory(
                        dir_id=self._id_factory(),
                        dir_name=normalized_name,
                        parent_id=parent.dir_id,
                        board_id=board_id,
                        creator_id=self._current_user.user_id,
                    )
                    unit_of_work.directories.add(
                        directory,
                        _format_timestamp(self._clock()),
                    )
                    unit_of_work.commit()
            except Exception as error:
                self._record_failure("directory.create.failed", source, error)
                raise
            visible_directory = _to_visible_directory(directory, root)
            self._record("directory.create.succeeded", visible_directory)
            return visible_directory

    def get_directory(self, board_id: str, dir_id: str) -> DirectoryView:
        """读取一个用户可见的非根目录。"""

        source = {"board_id": board_id, "dir_id": dir_id}
        with trace_scope():
            self._record("directory.get.started", source)
            try:
                with self._unit_of_work_factory() as unit_of_work:
                    directories, root = self._load_board_state(unit_of_work, board_id)
                    directory = next(
                        (item for item in directories if item.dir_id == dir_id),
                        None,
                    )
                    if directory is None or directory.parent_id is None:
                        raise DirectoryNotFoundError("目录不存在")
                    visible_directory = _to_visible_directory(directory, root)
            except Exception as error:
                self._record_failure("directory.get.failed", source, error)
                raise
            self._record("directory.get.succeeded", visible_directory)
            return visible_directory

    def list_directory_tree(self, board_id: str) -> tuple[DirectoryTreeNode, ...]:
        """返回隐藏内部根目录后的稳定目录树。"""

        source = {"board_id": board_id}
        with trace_scope():
            self._record("directory.tree.started", source)
            try:
                with self._unit_of_work_factory() as unit_of_work:
                    directories, root = self._load_board_state(unit_of_work, board_id)
                tree = _build_visible_tree(root, directories)
            except Exception as error:
                self._record_failure("directory.tree.failed", source, error)
                raise
            self._record("directory.tree.succeeded", tree)
            return tree

    def update_directory(
        self,
        board_id: str,
        dir_id: str,
        dir_name: str | None = None,
        parent_id: str | None | object = _UNSET,
    ) -> DirectoryView:
        """原子地改名和/或移动非根目录。"""

        if dir_name is None and parent_id is _UNSET:
            raise InvalidDirectoryRequestError("至少需要提供一个修改字段")
        source = {"board_id": board_id, "dir_id": dir_id, "dir_name": dir_name}
        if parent_id is not _UNSET:
            source["parent_id"] = parent_id
        with trace_scope():
            self._record("directory.update.started", source)
            try:
                updated = self._update_in_transaction(
                    board_id,
                    dir_id,
                    dir_name,
                    parent_id,
                )
            except Exception as error:
                self._record_failure("directory.update.failed", source, error)
                raise
            self._record("directory.update.succeeded", updated)
            return updated

    def delete_directory(self, board_id: str, dir_id: str) -> None:
        """递归删除一个用户可见的非根目录。"""

        source = {"board_id": board_id, "dir_id": dir_id}
        with trace_scope():
            self._record("directory.delete.started", source)
            try:
                with self._mutation_unit_of_work_factory() as unit_of_work:
                    self._require_board(unit_of_work, board_id)
                    directories = unit_of_work.directories.list_all(
                        board_id,
                        self._current_user.user_id,
                    )
                    current = unit_of_work.directories.get(
                        board_id,
                        self._current_user.user_id,
                        dir_id,
                    )
                    if current is None or current.parent_id is None:
                        raise DirectoryNotFoundError("目录不存在")
                    directory_ids = _subtree_ids(current.dir_id, directories)
                    timestamp = _format_timestamp(self._clock())
                    unit_of_work.items.mark_directories_deleted(
                        board_id,
                        self._current_user.user_id,
                        directory_ids,
                        self._revision_factory(),
                        timestamp,
                    )
                    if not unit_of_work.directories.delete(
                        board_id,
                        self._current_user.user_id,
                        dir_id,
                        timestamp,
                    ):
                        raise DirectoryNotFoundError("目录不存在")
                    unit_of_work.commit()
            except Exception as error:
                self._record_failure("directory.delete.failed", source, error)
                raise
            self._record("directory.delete.succeeded", current)

    def _update_in_transaction(
        self,
        board_id: str,
        dir_id: str,
        dir_name: str | None,
        parent_id: str | None | object,
    ) -> DirectoryView:
        """在一个 Unit of Work 内完成修改所需的全部校验和写入。"""

        with self._mutation_unit_of_work_factory() as unit_of_work:
            directories, root = self._load_board_state(unit_of_work, board_id)
            by_id = {directory.dir_id: directory for directory in directories}
            current = by_id.get(dir_id)
            if current is None or current.parent_id is None:
                raise DirectoryNotFoundError("目录不存在")

            final_name = (
                current.dir_name
                if dir_name is None
                else _normalize_directory_name(dir_name)
            )
            final_parent = current.parent_id
            if parent_id is not _UNSET:
                parent = self._resolve_parent(directories, root, parent_id)
                final_parent = parent.dir_id
                descendants = _descendant_ids(current.dir_id, directories)
                if final_parent == current.dir_id or final_parent in descendants:
                    raise DirectoryCycleError("目录不能移动到自身或子孙目录")
                new_depth = _directory_depth(parent, directories) + 1
                if new_depth + _subtree_height(current.dir_id, directories) > self._max_directory_depth:
                    raise DirectoryDepthExceededError("移动后的目录层级超过最大深度")

            _ensure_unique_name(
                directories,
                final_parent,
                final_name,
                exclude_dir_id=current.dir_id,
            )
            updated = unit_of_work.directories.update(
                board_id,
                self._current_user.user_id,
                current.dir_id,
                final_name,
                final_parent,
            )
            if updated is None:
                raise DirectoryNotFoundError("目录不存在")
            unit_of_work.commit()
            return _to_visible_directory(updated, root)

    def _load_board_state(
        self,
        unit_of_work: BoardUnitOfWork,
        board_id: str,
    ) -> tuple[list[Directory], Directory]:
        """校验 Board 并返回包含唯一根目录的完整目录状态。"""

        self._require_board(unit_of_work, board_id)
        directories = unit_of_work.directories.list_all(
            board_id,
            self._current_user.user_id,
        )
        roots = [directory for directory in directories if directory.parent_id is None]
        if len(roots) != 1:
            raise RuntimeError("Board 目录结构缺少唯一根目录")
        return directories, roots[0]

    def _require_board(self, unit_of_work: BoardUnitOfWork, board_id: str) -> None:
        """要求当前用户可以访问 Board。"""

        if unit_of_work.boards.get(board_id, self._current_user.user_id) is None:
            raise BoardNotFoundError("Board 不存在")

    @staticmethod
    def _resolve_parent(
        directories: list[Directory],
        root: Directory,
        parent_id: str | None | object,
    ) -> Directory:
        """把空父目录映射到内部根目录，并隐藏显式根目录 ID。"""

        if parent_id is None or parent_id is _UNSET:
            return root
        by_id = {directory.dir_id: directory for directory in directories}
        parent = by_id.get(str(parent_id))
        if parent is None or parent.parent_id is None:
            raise DirectoryNotFoundError("父目录不存在")
        return parent

    def _record(
        self,
        event_code: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """通过 fail-open 事件端口记录当前用户的目录操作。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._current_user.user_id,
            domain_model,
            error_code,
        )

    def _record_failure(
        self,
        event_code: str,
        domain_model: object,
        error: Exception,
    ) -> None:
        """把可预期领域异常或未知异常转换为稳定日志错误码。"""

        if isinstance(error, (DirectoryError, BoardError)):
            error_code = error.error_code
        else:
            error_code = "INTERNAL_ERROR"
        self._record(event_code, domain_model, error_code)


def _normalize_directory_name(dir_name: str) -> str:
    """去除首尾空白并验证目录名称长度。"""

    if not isinstance(dir_name, str):
        raise InvalidDirectoryRequestError("目录名称必须是字符串")
    normalized = dir_name.strip()
    if not MIN_DIRECTORY_NAME_LENGTH <= len(normalized) <= MAX_DIRECTORY_NAME_LENGTH:
        raise InvalidDirectoryRequestError(
            f"目录名称长度必须在 {MIN_DIRECTORY_NAME_LENGTH} 到 "
            f"{MAX_DIRECTORY_NAME_LENGTH} 个字符之间"
        )
    return normalized


def _ensure_unique_name(
    directories: list[Directory],
    parent_id: str,
    dir_name: str,
    exclude_dir_id: str | None = None,
) -> None:
    """确保同一父目录下不存在规范化后的同名目录。"""

    if any(
        directory.parent_id == parent_id
        and directory.dir_name == dir_name
        and directory.dir_id != exclude_dir_id
        for directory in directories
    ):
        raise DirectoryNameConflictError("同级目录名称不能重复")


def _directory_depth(directory: Directory, directories: list[Directory]) -> int:
    """计算目录深度；根目录为 0，并拒绝损坏的孤儿或环结构。"""

    by_id = {item.dir_id: item for item in directories}
    depth = 0
    current = directory
    visited: set[str] = set()
    while current.parent_id is not None:
        if current.dir_id in visited:
            raise RuntimeError("目录结构存在环")
        visited.add(current.dir_id)
        parent = by_id.get(current.parent_id)
        if parent is None or parent.board_id != current.board_id:
            raise RuntimeError("目录结构存在孤儿节点")
        depth += 1
        current = parent
    return depth


def _descendant_ids(dir_id: str, directories: list[Directory]) -> set[str]:
    """返回指定目录的全部后代 ID。"""

    children: dict[str, list[str]] = {}
    for directory in directories:
        if directory.parent_id is not None:
            children.setdefault(directory.parent_id, []).append(directory.dir_id)
    descendants: set[str] = set()
    stack = list(children.get(dir_id, []))
    while stack:
        child_id = stack.pop()
        if child_id in descendants:
            raise RuntimeError("目录结构存在环")
        descendants.add(child_id)
        stack.extend(children.get(child_id, []))
    return descendants


def _subtree_ids(dir_id: str, directories: list[Directory]) -> tuple[str, ...]:
    """稳定返回目标目录及其全部活动后代 ID。"""

    return tuple(sorted({dir_id, *_descendant_ids(dir_id, directories)}))


def _subtree_height(dir_id: str, directories: list[Directory]) -> int:
    """计算目录到最深后代的边数。"""

    children: dict[str, list[str]] = {}
    for directory in directories:
        if directory.parent_id is not None:
            children.setdefault(directory.parent_id, []).append(directory.dir_id)

    def height(current_id: str, visiting: set[str]) -> int:
        if current_id in visiting:
            raise RuntimeError("目录结构存在环")
        child_ids = children.get(current_id, [])
        if not child_ids:
            return 0
        next_visiting = {*visiting, current_id}
        return 1 + max(height(child_id, next_visiting) for child_id in child_ids)

    return height(dir_id, set())


def _build_visible_tree(
    root: Directory,
    directories: list[Directory],
) -> tuple[DirectoryTreeNode, ...]:
    """校验结构并构建不包含内部根目录的稳定树。"""

    by_id = {directory.dir_id: directory for directory in directories}
    if len(by_id) != len(directories):
        raise RuntimeError("目录结构包含重复 ID")
    children: dict[str, list[Directory]] = {}
    for directory in directories:
        if directory.dir_id == root.dir_id:
            continue
        if directory.parent_id not in by_id:
            raise RuntimeError("目录结构存在孤儿节点")
        children.setdefault(directory.parent_id, []).append(directory)
    for siblings in children.values():
        siblings.sort(key=lambda item: (item.dir_name, item.dir_id))

    def build(directory: Directory, visiting: set[str]) -> DirectoryTreeNode:
        if directory.dir_id in visiting:
            raise RuntimeError("目录结构存在环")
        next_visiting = {*visiting, directory.dir_id}
        nested = tuple(build(child, next_visiting) for child in children.get(
            directory.dir_id, []
        ))
        visible_parent = None if directory.parent_id == root.dir_id else directory.parent_id
        return DirectoryTreeNode(
            dir_id=directory.dir_id,
            dir_name=directory.dir_name,
            parent_id=visible_parent,
            board_id=directory.board_id,
            creator_id=directory.creator_id,
            children=nested,
        )

    visible = tuple(build(child, {root.dir_id}) for child in children.get(root.dir_id, []))
    visited = {root.dir_id}

    def collect(node: DirectoryTreeNode) -> None:
        visited.add(node.dir_id)
        for child in node.children:
            collect(child)

    for node in visible:
        collect(node)
    if visited != set(by_id):
        raise RuntimeError("目录结构存在无法从根目录到达的节点")
    return visible


def _to_visible_directory(
    directory: Directory,
    root: Directory,
) -> DirectoryView:
    """将持久化实体映射为不暴露内部根目录 ID 的查询结果。"""

    return DirectoryView(
        dir_id=directory.dir_id,
        dir_name=directory.dir_name,
        parent_id=None if directory.parent_id == root.dir_id else directory.parent_id,
        board_id=directory.board_id,
        creator_id=directory.creator_id,
    )


def _format_timestamp(value: datetime) -> str:
    """将任意 datetime 统一转换为秒精度 UTC ISO 8601。"""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()
