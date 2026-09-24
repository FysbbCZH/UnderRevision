"""Snip 孤儿扫描与生命周期最终一致性维护。"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import PurePath
from uuid import uuid4

from underrevision.board.file.ports.object_storage import (
    ObjectStorageBase,
    ObjectStorageError,
    StoredObjectMetadata,
)
from underrevision.board.file.ports.repository import SnipObjectKeyConflictError
from underrevision.board.file.ports.unit_of_work import FileUnitOfWork
from underrevision.models.auth import UserIdentity
from underrevision.models.board.snip import (
    Snip,
    SnipSource,
    SnipStatus,
    SnipType,
)
from underrevision.observability.context import trace_scope
from underrevision.observability.ports import EventLogger, safe_record_event


DEFAULT_BATCH_SIZE = 100
MANAGED_PREFIX = "snip/files"
MANAGED_KEY_PATTERN = re.compile(r"^snip/files/([0-9a-f]{64})-(.+)$")
SYSTEM_USER = UserIdentity(user_name="system", user_id="system")


class SnipMaintenance:
    """单协程顺序扫描孤儿并推进 ACTIVE/REVOKE 生命周期。"""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], FileUnitOfWork],
        mutation_unit_of_work_factory: Callable[[], FileUnitOfWork],
        object_storage: ObjectStorageBase,
        grace_period_seconds: int,
        current_user: UserIdentity = SYSTEM_USER,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
        event_logger: EventLogger | None = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
        poll_interval_seconds: float = 5.0,
    ) -> None:
        """注入读写事务、对象存储、宽限期和调度参数。"""

        if grace_period_seconds < 1:
            raise ValueError("Snip 宽限期必须大于等于 1 秒")
        if batch_size < 1 or poll_interval_seconds <= 0:
            raise ValueError("维护批次和轮询间隔必须为正数")
        self._unit_of_work_factory = unit_of_work_factory
        self._mutation_unit_of_work_factory = mutation_unit_of_work_factory
        self._object_storage = object_storage
        self._grace_period_seconds = grace_period_seconds
        self._current_user = current_user
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._event_logger = event_logger
        self._batch_size = batch_size
        self._poll_interval_seconds = poll_interval_seconds

    async def run_forever(self) -> None:
        """在线程中运行同步维护轮次，并响应应用关闭取消。"""

        while True:
            try:
                await asyncio.to_thread(self.run_once)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self._record(
                    "snip.maintenance.run.failed",
                    {"result": "retry_next_round"},
                    getattr(error, "error_code", "INTERNAL_ERROR"),
                )
            await asyncio.sleep(self._poll_interval_seconds)

    def run_once(self) -> None:
        """先补登记孤儿对象，再运行一个有界生命周期清理轮次。"""

        now = self._clock()
        cutoff = now - timedelta(seconds=self._grace_period_seconds)
        formatted_now = _format_timestamp(now)
        formatted_cutoff = _format_timestamp(cutoff)
        with trace_scope():
            self._record(
                "snip.maintenance.started",
                {"before": formatted_cutoff, "batch_size": self._batch_size},
            )
            self._scan_orphans(now)
            for status, handler in (
                (SnipStatus.ACTIVE, self._revoke_unreferenced_active),
                (SnipStatus.REVOKE, self._delete_revoked),
            ):
                for snip in self._list_candidates(status, formatted_cutoff):
                    try:
                        handler(snip, formatted_cutoff, formatted_now)
                    except asyncio.CancelledError:
                        raise
                    except Exception as error:
                        self._record(
                            "snip.maintenance.item.failed",
                            snip,
                            getattr(error, "error_code", "INTERNAL_ERROR"),
                        )
            self._record("snip.maintenance.succeeded", {"before": formatted_cutoff})

    def _scan_orphans(self, now: datetime) -> None:
        """扫描托管前缀，并为有完整身份的孤儿补建 REVOKE Snip。"""

        registered = 0
        for entry in self._object_storage.list_objects(MANAGED_PREFIX):
            if registered >= self._batch_size:
                break
            with self._unit_of_work_factory() as unit_of_work:
                if unit_of_work.snips.get_by_object_key(entry.object_key) is not None:
                    continue
            try:
                name, expected_fingerprint = _parse_managed_key(entry.object_key)
                metadata = self._object_storage.stat(entry.object_key)
                if (
                    metadata.size != entry.size
                    or metadata.finger_print != expected_fingerprint
                ):
                    raise ValueError("对象内容与 object key 指纹不一致")
                if self._register_orphan(name, metadata, now):
                    registered += 1
            except (ObjectStorageError, OSError, ValueError) as error:
                self._record(
                    "snip.orphan.invalid",
                    {"object_key": entry.object_key, "reason": str(error)},
                    "FILE_OBJECT_UNAVAILABLE",
                )

    def _register_orphan(
        self,
        name: str,
        metadata: StoredObjectMetadata,
        now: datetime,
    ) -> bool:
        """在互斥事务中复查并补建一个 REVOKE Snip。"""

        try:
            with self._mutation_unit_of_work_factory() as unit_of_work:
                if unit_of_work.snips.get_by_object_key(metadata.object_key) is not None:
                    return False
                snip = Snip(
                    snip_id=self._id_factory(),
                    type=SnipType.FILE,
                    source=SnipSource.LOCAL,
                    finger_print=metadata.finger_print,
                    name=name,
                    size=metadata.size,
                    object_key=metadata.object_key,
                    status=SnipStatus.REVOKE,
                    update_at=now,
                )
                unit_of_work.snips.add(snip)
                unit_of_work.commit()
        except SnipObjectKeyConflictError:
            return False
        self._record("snip.orphan.registered", snip)
        return True

    def _list_candidates(self, status: SnipStatus, before: str) -> list[Snip]:
        """按稳定顺序读取一个状态的有界候选。"""

        with self._unit_of_work_factory() as unit_of_work:
            return unit_of_work.snips.list_status_before(
                status,
                before,
                self._batch_size,
            )

    def _revoke_unreferenced_active(
        self,
        snip: Snip,
        before: str,
        update_at: str,
    ) -> None:
        """在同一互斥事务内检查全局零引用并撤销 ACTIVE Snip。"""

        with self._mutation_unit_of_work_factory() as unit_of_work:
            if unit_of_work.snips.has_active_item_references(snip.snip_id):
                return
            changed = unit_of_work.snips.transition_before(
                snip.snip_id,
                SnipStatus.ACTIVE,
                SnipStatus.REVOKE,
                before,
                update_at,
            )
            if changed:
                unit_of_work.commit()
                self._record("snip.cleanup.active.revoked", snip)

    def _delete_revoked(self, snip: Snip, before: str, update_at: str) -> None:
        """持有写事务完成幂等对象删除和 REVOKE → DELETE。"""

        with self._mutation_unit_of_work_factory() as unit_of_work:
            current = unit_of_work.snips.get(snip.snip_id)
            if (
                current is None
                or current.status is not SnipStatus.REVOKE
                or _format_timestamp(current.update_at) > before
            ):
                return
            self._object_storage.delete(current.object_key)
            changed = unit_of_work.snips.transition_before(
                current.snip_id,
                SnipStatus.REVOKE,
                SnipStatus.DELETE,
                before,
                update_at,
            )
            if changed:
                unit_of_work.commit()
                self._record("snip.cleanup.revoked.deleted", current)

    def _record(
        self,
        event_code: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """记录不会中断维护状态机的后台事件。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._current_user.user_id,
            domain_model,
            error_code,
        )


def _parse_managed_key(object_key: str) -> tuple[str, str]:
    """解析规范 object key，并拒绝嵌套路径或不安全文件名。"""

    matched = MANAGED_KEY_PATTERN.fullmatch(object_key)
    if matched is None:
        raise ValueError("object key 格式不合法")
    finger_print, name = matched.groups()
    if (
        not name
        or len(name) > 255
        or PurePath(name).name != name
        or "/" in name
        or "\\" in name
        or any(ord(character) < 32 for character in name)
    ):
        raise ValueError("object key 文件名不合法")
    return name, finger_print


def _format_timestamp(value: datetime) -> str:
    """统一输出可按字典序比较的 UTC ISO 8601 时间。"""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()
