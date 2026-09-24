"""Item 创建、查询、修改与删除服务。"""

from __future__ import annotations

from collections.abc import AsyncIterable, Callable, Iterable
from dataclasses import replace
from datetime import datetime, timezone
from uuid import uuid4

from underrevision.auth.mock import DEV_USER
from underrevision.board.directory.errors import DirectoryError, DirectoryNotFoundError
from underrevision.board.errors import BoardError, BoardNotFoundError
from underrevision.board.file.errors import SnipNotActiveError
from underrevision.board.item.errors import (
    InvalidItemRequestError,
    ItemError,
    ItemNotFoundError,
    ItemRevisionConflictError,
)
from underrevision.board.item.ports.file import ItemFileManager
from underrevision.board.ports.unit_of_work import BoardUnitOfWork
from underrevision.models.auth import UserIdentity
from underrevision.models.board.board import BoardRecord
from underrevision.models.board.item import (
    BoardCategory,
    Item,
    ItemSourceType,
    ItemStatus,
    ItemView,
)
from underrevision.models.board.snip import SnipStatus
from underrevision.observability.context import trace_scope
from underrevision.observability.ports import EventLogger, safe_record_event


MIN_ITEM_NAME_LENGTH = 1
MAX_ITEM_NAME_LENGTH = 255
_UNSET = object()


class ItemService:
    """维护 ACTIVE Item 的领域不变量和 revision 并发令牌。"""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], BoardUnitOfWork],
        immediate_unit_of_work_factory: Callable[[], BoardUnitOfWork],
        file_manager: ItemFileManager,
        current_user: UserIdentity = DEV_USER,
        id_factory: Callable[[], str] | None = None,
        revision_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
        event_logger: EventLogger | None = None,
    ) -> None:
        """注入事务边界、身份和可测试的 ID/时间能力。"""

        self._unit_of_work_factory = unit_of_work_factory
        self._immediate_unit_of_work_factory = immediate_unit_of_work_factory
        self._file_manager = file_manager
        self._current_user = current_user
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._revision_factory = revision_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._event_logger = event_logger

    async def create_file_item(
        self,
        board_id: str,
        item_name: str,
        file_name: str,
        finger_print: str,
        size: int,
        chunks: AsyncIterable[bytes],
        directory_id: str | None = None,
        categories: Iterable[BoardCategory | str] | None = None,
    ) -> ItemView:
        """准备本地文件，并在一个最终事务中原子创建 Snip 与 Item。"""

        source = {"board_id": board_id, "file_name": file_name}
        with trace_scope():
            self._record("item.create.started", source)
            try:
                normalized_name = _normalize_item_name(item_name)
                normalized_categories = _normalize_categories(categories)
                # 上传前只读校验可尽早拒绝确定性错误，但最终事务仍会复查。
                with self._unit_of_work_factory() as unit_of_work:
                    board = self._require_board(unit_of_work, board_id)
                    self._resolve_directory_id(unit_of_work, board, directory_id)
                prepared = await self._file_manager.prepare_file(
                    file_name,
                    finger_print,
                    size,
                    chunks,
                )
                with self._immediate_unit_of_work_factory() as unit_of_work:
                    board = self._require_board(unit_of_work, board_id)
                    target_directory_id = self._resolve_directory_id(
                        unit_of_work,
                        board,
                        directory_id,
                    )
                    snip = self._file_manager.converge_snip(unit_of_work, prepared)
                    if snip.status is not SnipStatus.ACTIVE:
                        raise SnipNotActiveError("只有 ACTIVE Snip 可以创建 Item")
                    item = Item(
                        item_id=self._id_factory(),
                        item_name=normalized_name,
                        item_source_type=ItemSourceType.SNIP,
                        item_source_id=snip.snip_id,
                        item_category=normalized_categories,
                        directory_id=target_directory_id,
                        board_id=board_id,
                        creator_id=self._current_user.user_id,
                        status=ItemStatus.ACTIVE,
                        revision=self._revision_factory(),
                    )
                    unit_of_work.items.add(item, _format_timestamp(self._clock()))
                    unit_of_work.commit()
                result = _to_view(item, board.root_directory_id)
            except Exception as error:
                self._record_failure("item.create.failed", source, error)
                raise
            self._record("item.create.succeeded", result)
            return result

    def get_item(self, board_id: str, item_id: str) -> ItemView:
        """读取当前用户可见的 ACTIVE Item。"""

        source = {"board_id": board_id, "item_id": item_id}
        with trace_scope():
            self._record("item.get.started", source)
            try:
                with self._unit_of_work_factory() as unit_of_work:
                    board = self._require_board(unit_of_work, board_id)
                    item = unit_of_work.items.get_active(
                        board_id,
                        self._current_user.user_id,
                        item_id,
                    )
                if item is None:
                    raise ItemNotFoundError("Item 不存在")
                result = _to_view(item, board.root_directory_id)
            except Exception as error:
                self._record_failure("item.get.failed", source, error)
                raise
            self._record("item.get.succeeded", result)
            return result

    def update_item(
        self,
        board_id: str,
        item_id: str,
        expected_revision: str,
        item_name: str | object = _UNSET,
        directory_id: str | None | object = _UNSET,
        categories: Iterable[BoardCategory | str] | object = _UNSET,
    ) -> ItemView:
        """按 revision 原子修改名称、目录和/或分类。"""

        if item_name is _UNSET and directory_id is _UNSET and categories is _UNSET:
            raise InvalidItemRequestError("至少需要提供一个修改字段")
        source = {"board_id": board_id, "item_id": item_id}
        with trace_scope():
            self._record("item.update.started", source)
            try:
                with self._immediate_unit_of_work_factory() as unit_of_work:
                    board = self._require_board(unit_of_work, board_id)
                    current = self._require_item(unit_of_work, board_id, item_id)
                    _require_revision(current, expected_revision)
                    final_name = (
                        current.item_name
                        if item_name is _UNSET
                        else _normalize_item_name(item_name)
                    )
                    final_directory_id = current.directory_id
                    if directory_id is not _UNSET:
                        final_directory_id = self._resolve_directory_id(
                            unit_of_work,
                            board,
                            directory_id,
                        )
                    final_categories = current.item_category
                    if categories is not _UNSET:
                        final_categories = _normalize_categories(categories)
                    updated_record = replace(
                        current,
                        item_name=final_name,
                        directory_id=final_directory_id,
                        item_category=final_categories,
                        revision=self._revision_factory(),
                    )
                    updated = unit_of_work.items.update_active(
                        updated_record,
                        expected_revision,
                        _format_timestamp(self._clock()),
                    )
                    if updated is None:
                        raise ItemRevisionConflictError("Item revision 已变化")
                    unit_of_work.commit()
                result = _to_view(updated, board.root_directory_id)
            except Exception as error:
                self._record_failure("item.update.failed", source, error)
                raise
            self._record("item.update.succeeded", result)
            return result

    def delete_item(
        self,
        board_id: str,
        item_id: str,
        expected_revision: str,
    ) -> None:
        """按 revision 将 ACTIVE Item 永久标记为 DELETE。"""

        source = {"board_id": board_id, "item_id": item_id}
        with trace_scope():
            self._record("item.delete.started", source)
            try:
                with self._immediate_unit_of_work_factory() as unit_of_work:
                    self._require_board(unit_of_work, board_id)
                    current = self._require_item(unit_of_work, board_id, item_id)
                    _require_revision(current, expected_revision)
                    if not unit_of_work.items.mark_deleted(
                        board_id,
                        self._current_user.user_id,
                        item_id,
                        expected_revision,
                        self._revision_factory(),
                        _format_timestamp(self._clock()),
                    ):
                        raise ItemRevisionConflictError("Item revision 已变化")
                    unit_of_work.commit()
            except Exception as error:
                self._record_failure("item.delete.failed", source, error)
                raise
            self._record("item.delete.succeeded", current)

    def _require_board(
        self,
        unit_of_work: BoardUnitOfWork,
        board_id: str,
    ) -> BoardRecord:
        """返回当前用户可见的 Board。"""

        board = unit_of_work.boards.get(board_id, self._current_user.user_id)
        if board is None:
            raise BoardNotFoundError("Board 不存在")
        return board

    def _require_item(
        self,
        unit_of_work: BoardUnitOfWork,
        board_id: str,
        item_id: str,
    ) -> Item:
        """返回当前用户可见的 ACTIVE Item。"""

        item = unit_of_work.items.get_active(
            board_id,
            self._current_user.user_id,
            item_id,
        )
        if item is None:
            raise ItemNotFoundError("Item 不存在")
        return item

    def _resolve_directory_id(
        self,
        unit_of_work: BoardUnitOfWork,
        board: BoardRecord,
        directory_id: str | None | object,
    ) -> str:
        """把空目录映射为根目录，并验证显式目录仍然活动。"""

        if directory_id is None:
            return board.root_directory_id
        directory = unit_of_work.directories.get(
            board.board.board_id,
            self._current_user.user_id,
            str(directory_id),
        )
        if directory is None:
            raise DirectoryNotFoundError("目录不存在")
        return directory.dir_id

    def _record(
        self,
        event_code: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """通过 fail-open 事件端口记录 Item 操作。"""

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
        """把可预期领域异常转换为稳定日志错误码。"""

        if isinstance(error, (ItemError, BoardError, DirectoryError)) or hasattr(
            error, "error_code"
        ):
            error_code = str(getattr(error, "error_code"))
        else:
            error_code = "INTERNAL_ERROR"
        self._record(event_code, domain_model, error_code)


def _normalize_item_name(item_name: object) -> str:
    """去除名称首尾空白并验证长度。"""

    if not isinstance(item_name, str):
        raise InvalidItemRequestError("Item 名称必须是字符串")
    normalized = item_name.strip()
    if not MIN_ITEM_NAME_LENGTH <= len(normalized) <= MAX_ITEM_NAME_LENGTH:
        raise InvalidItemRequestError("Item 名称长度必须在 1 到 255 个字符之间")
    return normalized


def _normalize_categories(
    categories: Iterable[BoardCategory | str] | None | object,
) -> tuple[BoardCategory, ...]:
    """解析、去重和规范排序分类，并保证 ALL 与其他分类互斥。"""

    if categories is None:
        return (BoardCategory.ALL,)
    if isinstance(categories, (str, bytes)) or not isinstance(categories, Iterable):
        raise InvalidItemRequestError("Item 分类必须是列表")
    try:
        normalized = tuple(
            sorted(
                {BoardCategory(category) for category in categories},
                key=lambda category: category.value,
            )
        )
    except ValueError as error:
        raise InvalidItemRequestError("Item 分类包含未知值") from error
    if not normalized:
        raise InvalidItemRequestError("Item 分类不能为空")
    if BoardCategory.ALL in normalized and len(normalized) > 1:
        raise InvalidItemRequestError("ALL 不能与其他 Item 分类同时使用")
    return normalized


def _require_revision(item: Item, expected_revision: str) -> None:
    """比较客户端乐观锁令牌。"""

    if not expected_revision or item.revision != expected_revision:
        raise ItemRevisionConflictError("Item revision 已变化")


def _to_view(item: Item, root_directory_id: str) -> ItemView:
    """隐藏内部根目录 ID。"""

    return ItemView(
        item_id=item.item_id,
        item_name=item.item_name,
        item_source_type=item.item_source_type,
        item_source_id=item.item_source_id,
        item_category=item.item_category,
        directory_id=(
            None if item.directory_id == root_directory_id else item.directory_id
        ),
        board_id=item.board_id,
        creator_id=item.creator_id,
        status=item.status,
        revision=item.revision,
        extra_params=item.extra_params,
    )


def _format_timestamp(value: datetime) -> str:
    """统一输出 UTC ISO 8601 时间。"""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()
