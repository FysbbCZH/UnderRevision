"""对象优先的文件上传、恢复与受控下载服务。"""

from __future__ import annotations

import re
from collections.abc import AsyncIterable, Callable, Iterator
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import PurePath
from uuid import uuid4

from underrevision.auth.mock import DEV_USER
from underrevision.board.errors import BoardError, BoardNotFoundError
from underrevision.board.file.errors import (
    FileError,
    FileIntegrityMismatchError,
    FileObjectUnavailableError,
    InvalidItemFileRequestError,
    SnipNotActiveError,
)
from underrevision.board.file.format import (
    validate_stored_chunks,
    validate_upload_chunks,
)
from underrevision.board.file.models import FileManageContext, Operation, PreparedFile
from underrevision.board.file.ports.object_storage import (
    ObjectAlreadyExistsError,
    ObjectIntegrityError,
    ObjectNotFoundError,
    ObjectStorageBase,
)
from underrevision.board.file.ports.repository import SnipObjectKeyConflictError
from underrevision.board.file.ports.unit_of_work import FileUnitOfWork
from underrevision.board.item.errors import ItemNotFoundError
from underrevision.board.ports.unit_of_work import BoardUnitOfWork
from underrevision.models.auth import UserIdentity
from underrevision.models.board.snip import (
    Snip,
    SnipSource,
    SnipStatus,
    SnipType,
)
from underrevision.observability.context import trace_scope
from underrevision.observability.ports import EventLogger, safe_record_event


FINGERPRINT_PATTERN = re.compile(r"^[0-9a-f]{64}$")
MAX_FILE_NAME_LENGTH = 255


class FileService:
    """编排对象存储优先、数据库最终收敛的文件生命周期。"""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], BoardUnitOfWork],
        immediate_unit_of_work_factory: Callable[[], FileUnitOfWork],
        object_storage: ObjectStorageBase,
        max_text_file_size: int,
        current_user: UserIdentity = DEV_USER,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
        event_logger: EventLogger | None = None,
    ) -> None:
        """注入事务、对象存储、限制和可测试基础能力。"""

        self._unit_of_work_factory = unit_of_work_factory
        self._immediate_unit_of_work_factory = immediate_unit_of_work_factory
        self._object_storage = object_storage
        self._max_text_file_size = max_text_file_size
        self._current_user = current_user
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._event_logger = event_logger

    async def prepare_file(
        self,
        file_name: str,
        finger_print: str,
        size: int,
        chunks: AsyncIterable[bytes],
    ) -> PreparedFile:
        """使对象完整就绪，但把最终 Snip 写入留给外部组合事务。"""

        normalized_name = _normalize_file_name(file_name)
        normalized_fingerprint = _normalize_fingerprint(finger_print)
        _validate_file_size(size, self._max_text_file_size)
        context = FileManageContext(
            file_name=normalized_name,
            object_key=_build_object_key(normalized_fingerprint, normalized_name),
            finger_print=normalized_fingerprint,
            creator_id=self._current_user.user_id,
            operation=Operation.UPLOAD,
        )
        with trace_scope():
            self._record("file.prepare.started", context)
            try:
                existing = self._find_existing(context)
                reusable = existing is not None and self._prepare_existing(existing)
                if not reusable:
                    await self._object_storage.put_if_absent(
                        context.object_key,
                        validate_upload_chunks(normalized_name, chunks),
                        context.finger_print,
                        size,
                        self._max_text_file_size,
                    )
                result = PreparedFile(context=context, size=size)
            except ObjectIntegrityError as error:
                domain_error = FileIntegrityMismatchError(str(error))
                self._record_failure("file.prepare.failed", context, domain_error)
                raise domain_error from error
            except ObjectAlreadyExistsError as error:
                domain_error = FileObjectUnavailableError(str(error))
                self._record_failure("file.prepare.failed", context, domain_error)
                raise domain_error from error
            except Exception as error:
                self._record_failure("file.prepare.failed", context, error)
                raise
            self._record("file.prepare.succeeded", result)
            return result

    def converge_snip(
        self,
        unit_of_work: FileUnitOfWork,
        prepared: PreparedFile,
    ) -> Snip:
        """在调用方事务内复查对象身份并创建或激活 Snip，不自行提交。"""

        context = prepared.context
        existing = unit_of_work.snips.get_by_object_identity(
            context.object_key,
            context.finger_print,
        )
        conflict = unit_of_work.snips.get_by_object_key(context.object_key)
        if existing is None and conflict is not None:
            raise FileObjectUnavailableError("object key 已关联不同指纹")
        try:
            metadata = self._object_storage.stat(context.object_key)
        except ObjectNotFoundError as error:
            raise FileObjectUnavailableError("文件对象不存在") from error
        if (
            metadata.size != prepared.size
            or metadata.finger_print != context.finger_print
        ):
            raise FileObjectUnavailableError("文件对象完整性校验失败")

        now = self._clock()
        if existing is not None:
            changed = unit_of_work.snips.transition(
                existing.snip_id,
                (existing.status,),
                SnipStatus.ACTIVE,
                _format_timestamp(now),
            )
            if not changed:
                raise FileObjectUnavailableError("Snip 激活发生并发冲突")
            result = replace(existing, status=SnipStatus.ACTIVE, update_at=now)
            self._record("snip.converge.succeeded", result)
            return result

        result = Snip(
            snip_id=self._id_factory(),
            type=SnipType.FILE,
            source=SnipSource.LOCAL,
            finger_print=context.finger_print,
            name=context.file_name,
            size=prepared.size,
            object_key=context.object_key,
            status=SnipStatus.ACTIVE,
            update_at=now,
        )
        try:
            unit_of_work.snips.add(result)
        except SnipObjectKeyConflictError as error:
            raise FileObjectUnavailableError("Snip 唯一约束冲突") from error
        self._record("snip.converge.succeeded", result)
        return result

    def download_item(
        self,
        board_id: str,
        item_id: str,
    ) -> tuple[Snip, Iterator[bytes]]:
        """通过 ACTIVE Board Item 校验边界后返回惰性文件流。"""

        with self._unit_of_work_factory() as unit_of_work:
            self._require_board(unit_of_work, board_id)
            item = unit_of_work.items.get_active(
                board_id,
                self._current_user.user_id,
                item_id,
            )
            if item is None:
                raise ItemNotFoundError("Item 不存在")
            snip = unit_of_work.snips.get(item.item_source_id)
        if snip is None or snip.status is not SnipStatus.ACTIVE:
            raise SnipNotActiveError("Item 对应文件尚不可用")
        try:
            metadata = self._object_storage.stat(snip.object_key)
            if metadata.size != snip.size or metadata.finger_print != snip.finger_print:
                raise FileObjectUnavailableError("文件对象完整性校验失败")
            return snip, self._object_storage.open_read(snip.object_key)
        except ObjectNotFoundError as error:
            raise FileObjectUnavailableError("文件对象不存在") from error

    def _find_existing(self, context: FileManageContext) -> Snip | None:
        """预查相同对象身份，并显式拒绝同 key 不同指纹。"""

        with self._unit_of_work_factory() as unit_of_work:
            existing = unit_of_work.snips.get_by_object_identity(
                context.object_key,
                context.finger_print,
            )
            conflict = unit_of_work.snips.get_by_object_key(context.object_key)
        if existing is None and conflict is not None:
            raise FileObjectUnavailableError("object key 已关联不同指纹")
        return existing

    def _prepare_existing(self, candidate: Snip) -> bool:
        """复用完整对象，或淘汰损坏的 REVOKE 后要求重新上传。"""

        with self._immediate_unit_of_work_factory() as unit_of_work:
            current = unit_of_work.snips.get_by_object_identity(
                candidate.object_key,
                candidate.finger_print,
            )
            if current is None:
                return False
            object_complete = self._object_matches(current)
            if current.status is SnipStatus.REVOKE and not object_complete:
                # Spec 要求严格按“删对象 → Snip DELETE”顺序完成后再重传。
                self._object_storage.delete(current.object_key)
                changed = unit_of_work.snips.transition(
                    current.snip_id,
                    (SnipStatus.REVOKE,),
                    SnipStatus.DELETE,
                    _format_timestamp(self._clock()),
                )
                if not changed:
                    raise FileObjectUnavailableError("Snip 恢复发生并发冲突")
                unit_of_work.commit()
                return False
            if not object_complete:
                raise FileObjectUnavailableError("既有文件对象缺失或损坏")
            self._validate_existing_format(current)
            return True

    def _object_matches(self, snip: Snip) -> bool:
        """判断实际对象是否与 Snip 的大小和 SHA-256 完全一致。"""

        try:
            metadata = self._object_storage.stat(snip.object_key)
        except ObjectNotFoundError:
            return False
        return metadata.size == snip.size and metadata.finger_print == snip.finger_print

    def _validate_existing_format(self, snip: Snip) -> None:
        """复核既有对象格式，不读取或信任重复请求的上传体。"""

        try:
            validate_stored_chunks(
                snip.name,
                self._object_storage.open_read(snip.object_key),
            )
        except ObjectNotFoundError as error:
            # stat 与实际读取之间对象仍可能被并发清理，需要稳定收敛为不可用。
            raise FileObjectUnavailableError("文件对象不存在") from error

    def _require_board(self, unit_of_work: BoardUnitOfWork, board_id: str) -> None:
        """要求当前用户可以访问 Board。"""

        if unit_of_work.boards.get(board_id, self._current_user.user_id) is None:
            raise BoardNotFoundError("Board 不存在")

    def _record(
        self,
        event_code: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """记录文件领域事件。"""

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
        """把领域错误转换为稳定日志错误码。"""

        if isinstance(error, (FileError, BoardError)) or hasattr(error, "error_code"):
            error_code = str(getattr(error, "error_code"))
        else:
            error_code = "INTERNAL_ERROR"
        self._record(event_code, domain_model, error_code)


def _normalize_file_name(file_name: str) -> str:
    """验证文件名是单个安全路径组件。"""

    if not isinstance(file_name, str):
        raise InvalidItemFileRequestError("文件名必须是字符串")
    normalized = file_name.strip()
    if (
        not normalized
        or len(normalized) > MAX_FILE_NAME_LENGTH
        or PurePath(normalized).name != normalized
        or "/" in normalized
        or "\\" in normalized
        or any(ord(character) < 32 for character in normalized)
    ):
        raise InvalidItemFileRequestError("文件名不合法")
    return normalized


def _normalize_fingerprint(finger_print: str) -> str:
    """要求前端提供规范的小写 SHA-256。"""

    if not isinstance(finger_print, str) or not FINGERPRINT_PATTERN.fullmatch(
        finger_print
    ):
        raise InvalidItemFileRequestError("finger_print 必须是小写 SHA-256")
    return finger_print


def _validate_file_size(size: int, maximum: int) -> None:
    """校验声明的字节数。"""

    if isinstance(size, bool) or not isinstance(size, int) or not 0 <= size <= maximum:
        raise InvalidItemFileRequestError("文件大小超出允许范围")


def _build_object_key(finger_print: str, file_name: str) -> str:
    """按 Spec 生成不含 Board 归属的稳定 object key。"""

    return f"snip/files/{finger_print}-{file_name}"


def _format_timestamp(value: datetime) -> str:
    """统一输出 UTC ISO 8601 时间。"""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()
