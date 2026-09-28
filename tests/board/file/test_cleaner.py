"""SnipMaintenance 孤儿扫描和生命周期收敛测试。"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from underrevision.board.file.cleaner import SnipMaintenance
from underrevision.board.file.persistence.local.object_storage import LocalObjectStorage
from underrevision.board.file.service import FileService
from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.board.persistence.sqlite.unit_of_work import SQLiteUnitOfWork
from underrevision.database.sqlite import SQLiteDB
from underrevision.models.board.board import Board
from underrevision.models.board.directory import Directory
from underrevision.models.board.item import (
    BoardCategory,
    Item,
    ItemSourceType,
    ItemStatus,
)
from underrevision.models.board.snip import (
    Snip,
    SnipSource,
    SnipStatus,
    SnipType,
)


NOW = datetime(2026, 9, 25, 12, tzinfo=timezone.utc)


async def _chunks(content: bytes):
    """提供单个异步文件分块。"""

    yield content


def _finger_print(content: bytes) -> str:
    """计算内容 SHA-256。"""

    return hashlib.sha256(content).hexdigest()


def _seed(tmp_path: Path) -> tuple[SQLiteDB, LocalObjectStorage]:
    """创建维护测试数据库和本地对象存储。"""

    database = SQLiteDB(tmp_path / "maintenance.db")
    initialize_board_schema(database)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(
            Board("board-1", "Board", "dev123456"),
            Directory("root-1", "~/", None, "board-1", "dev123456"),
            (NOW - timedelta(minutes=10)).isoformat(),
        )
        unit_of_work.commit()
    return database, LocalObjectStorage(tmp_path / "objects")


def _add_snip(
    database: SQLiteDB,
    snip_id: str,
    status: SnipStatus,
    update_at: datetime,
) -> Snip:
    """插入具有唯一 object key 的维护候选。"""

    marker = snip_id.removeprefix("snip-")[0]
    finger_print = marker * 64
    snip = Snip(
        snip_id,
        SnipType.FILE,
        SnipSource.LOCAL,
        finger_print,
        f"{snip_id}.txt",
        4,
        f"snip/files/{finger_print}-{snip_id}.txt",
        status,
        update_at,
    )
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.snips.add(snip)
        unit_of_work.commit()
    return snip


def _status(database: SQLiteDB, snip_id: str) -> SnipStatus:
    """读取包括 DELETE 在内的 Snip 状态。"""

    with SQLiteUnitOfWork(database) as unit_of_work:
        snip = unit_of_work.snips.get(snip_id, include_deleted=True)
    assert snip is not None
    return snip.status


def _maintenance(
    database: SQLiteDB,
    storage: LocalObjectStorage,
    **kwargs,
) -> SnipMaintenance:
    """创建固定时钟的维护器。"""

    ids = iter(f"orphan-{index}" for index in range(1, 20))
    return SnipMaintenance(
        lambda: SQLiteUnitOfWork(database),
        lambda: SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE"),
        storage,
        grace_period_seconds=30,
        id_factory=lambda: next(ids),
        clock=lambda: NOW,
        **kwargs,
    )


def test_maintenance_advances_global_reference_and_delete_states(
    tmp_path: Path,
) -> None:
    """一轮维护应撤销零引用 ACTIVE、保留引用并删除超期 REVOKE。"""

    database, storage = _seed(tmp_path)
    old = NOW - timedelta(minutes=2)
    active_free = _add_snip(database, "snip-a", SnipStatus.ACTIVE, old)
    active_used = _add_snip(database, "snip-b", SnipStatus.ACTIVE, old)
    revoked_present = _add_snip(database, "snip-c", SnipStatus.REVOKE, old)
    revoked_missing = _add_snip(database, "snip-d", SnipStatus.REVOKE, old)
    fresh_revoked = _add_snip(
        database,
        "snip-e",
        SnipStatus.REVOKE,
        NOW - timedelta(seconds=5),
    )
    del active_free, revoked_missing, fresh_revoked
    target = tmp_path / "objects" / revoked_present.object_key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"text")
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.items.add(
            Item(
                "item-1",
                "Used",
                ItemSourceType.SNIP,
                active_used.snip_id,
                (BoardCategory.ALL,),
                "root-1",
                "board-1",
                "dev123456",
                ItemStatus.ACTIVE,
                "revision-1",
            ),
            old.isoformat(),
        )
        unit_of_work.commit()

    _maintenance(database, storage).run_once()

    assert _status(database, "snip-a") is SnipStatus.REVOKE
    assert _status(database, "snip-b") is SnipStatus.ACTIVE
    assert _status(database, "snip-c") is SnipStatus.DELETE
    assert _status(database, "snip-d") is SnipStatus.DELETE
    assert _status(database, "snip-e") is SnipStatus.REVOKE
    assert not storage.exists(revoked_present.object_key)


def test_orphan_scan_registers_fresh_revoked_snip(
    tmp_path: Path,
    event_logger,
) -> None:
    """完整孤儿应以 system 身份补建 REVOKE，legacy 前缀不参与扫描。"""

    database, storage = _seed(tmp_path)
    content = b"orphan"
    finger_print = _finger_print(content)
    object_key = f"snip/files/{finger_print}-paper.txt"
    target = tmp_path / "objects" / object_key
    target.parent.mkdir(parents=True)
    target.write_bytes(content)
    legacy = tmp_path / "objects" / "boards/board-1/snip/files/legacy.txt"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"legacy")

    _maintenance(database, storage, event_logger=event_logger).run_once()

    with SQLiteUnitOfWork(database) as unit_of_work:
        snip = unit_of_work.snips.get_by_object_identity(object_key, finger_print)
    assert snip is not None
    assert snip.status is SnipStatus.REVOKE
    assert snip.name == "paper.txt"
    assert snip.size == len(content)
    assert storage.exists(legacy.relative_to(tmp_path / "objects").as_posix())
    registered = next(
        event
        for event in event_logger.events
        if event["event_code"] == "snip.orphan.registered"
    )
    assert registered["user_id"] == "system"


def test_convergence_restores_snip_precreated_by_orphan_scan(tmp_path: Path) -> None:
    """扫描先补 REVOKE 时，随后组合事务应把同一 Snip 激活。"""

    database, storage = _seed(tmp_path)
    content = b"race"
    finger_print = _finger_print(content)
    object_key = f"snip/files/{finger_print}-paper.txt"
    target = tmp_path / "objects" / object_key
    target.parent.mkdir(parents=True)
    target.write_bytes(content)
    _maintenance(database, storage).run_once()

    service = FileService(
        lambda: SQLiteUnitOfWork(database),
        lambda: SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE"),
        storage,
        1024,
        id_factory=lambda: "unexpected-new-snip",
        clock=lambda: NOW,
    )
    prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            finger_print,
            len(content),
            _chunks(content),
        )
    )
    with SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE") as unit_of_work:
        snip = service.converge_snip(unit_of_work, prepared)
        unit_of_work.commit()

    assert snip.status is SnipStatus.ACTIVE
    assert snip.snip_id.startswith("orphan-")


def test_invalid_orphan_is_preserved_without_snip(tmp_path: Path) -> None:
    """key 指纹与内容不一致的对象必须保留原物并等待人工审查。"""

    database, storage = _seed(tmp_path)
    object_key = f"snip/files/{'a' * 64}-paper.txt"
    target = tmp_path / "objects" / object_key
    target.parent.mkdir(parents=True)
    target.write_bytes(b"different")

    _maintenance(database, storage).run_once()

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.snips.get_by_object_key(object_key) is None
    assert storage.exists(object_key)


def test_maintenance_continues_after_one_delete_failure(tmp_path: Path) -> None:
    """单条对象删除失败不得阻止同一批次处理后续 Snip。"""

    class FailingStorage(LocalObjectStorage):
        """只对指定 key 注入删除失败。"""

        def delete(self, object_key: str) -> None:
            """模拟一个对象存储错误。"""

            if object_key.endswith("snip-a.txt"):
                raise OSError("forced delete failure")
            super().delete(object_key)

    database, _ = _seed(tmp_path)
    storage = FailingStorage(tmp_path / "objects")
    old = NOW - timedelta(minutes=2)
    _add_snip(database, "snip-a", SnipStatus.REVOKE, old)
    _add_snip(database, "snip-b", SnipStatus.REVOKE, old)

    _maintenance(database, storage).run_once()

    assert _status(database, "snip-a") is SnipStatus.REVOKE
    assert _status(database, "snip-b") is SnipStatus.DELETE


def test_maintenance_uses_grace_period_as_scan_interval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """每轮维护后应等待完整宽限期，避免后台任务频繁空扫描。"""

    database, storage = _seed(tmp_path)
    sleep_intervals: list[float] = []

    async def run_inline(function: Callable[[], None]) -> None:
        """在测试线程直接执行一轮同步维护。"""

        function()

    async def stop_after_first_sleep(seconds: float) -> None:
        """记录首个等待周期后终止无限循环。"""

        sleep_intervals.append(seconds)
        raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "to_thread", run_inline)
    monkeypatch.setattr(asyncio, "sleep", stop_after_first_sleep)

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(_maintenance(database, storage).run_forever())

    assert sleep_intervals == [30.0]
