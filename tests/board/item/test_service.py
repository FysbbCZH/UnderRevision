"""ItemService 本地文件组合用例测试。"""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from underrevision.board.directory.errors import DirectoryNotFoundError
from underrevision.board.file.cleaner import SnipMaintenance
from underrevision.board.file.persistence.local.object_storage import LocalObjectStorage
from underrevision.board.file.service import FileService
from underrevision.board.item.errors import (
    InvalidItemRequestError,
    ItemNotFoundError,
    ItemRevisionConflictError,
)
from underrevision.board.item.service import ItemService
from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.board.persistence.sqlite.unit_of_work import SQLiteUnitOfWork
from underrevision.database.sqlite import SQLiteDB
from underrevision.models.board.board import Board
from underrevision.models.board.directory import Directory
from underrevision.models.board.item import BoardCategory
from underrevision.models.board.snip import SnipStatus


NOW = datetime(2026, 9, 25, tzinfo=timezone.utc)


async def _chunks(*values: bytes):
    """按顺序提供异步上传分块。"""

    for value in values:
        yield value


def _finger_print(content: bytes) -> str:
    """计算测试内容的 SHA-256。"""

    return hashlib.sha256(content).hexdigest()


def _fixture(
    tmp_path: Path,
) -> tuple[ItemService, SQLiteDB, LocalObjectStorage, FileService]:
    """创建两个 Board、一个子目录和组合 Item 服务。"""

    database = SQLiteDB(tmp_path / "item-service.db")
    initialize_board_schema(database)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(
            Board("board-1", "Board 1", "dev123456"),
            Directory("root-1", "~/", None, "board-1", "dev123456"),
            NOW.isoformat(),
        )
        unit_of_work.boards.add(
            Board("board-2", "Board 2", "dev123456"),
            Directory("root-2", "~/", None, "board-2", "dev123456"),
            NOW.isoformat(),
        )
        unit_of_work.directories.add(
            Directory("dir-1", "Data", "root-1", "board-1", "dev123456"),
            NOW.isoformat(),
        )
        unit_of_work.commit()

    storage = LocalObjectStorage(tmp_path / "objects")
    snip_ids = iter(("snip-1", "snip-2", "snip-3"))
    file_service = FileService(
        lambda: SQLiteUnitOfWork(database),
        lambda: SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE"),
        storage,
        max_text_file_size=1024,
        id_factory=lambda: next(snip_ids),
        clock=lambda: NOW,
    )
    revisions = iter(("revision-1", "revision-2", "revision-3", "revision-4"))
    service = ItemService(
        lambda: SQLiteUnitOfWork(database),
        lambda: SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE"),
        file_service,
        id_factory=iter(("item-1", "item-2", "item-3")).__next__,
        revision_factory=lambda: next(revisions),
        clock=lambda: NOW,
    )
    return service, database, storage, file_service


def test_create_defaults_update_revision_and_delete(tmp_path: Path) -> None:
    """组合创建应应用默认值，后续修改和删除仍受 revision 保护。"""

    service, _, _, _ = _fixture(tmp_path)
    content = "本地论文".encode()
    created = asyncio.run(
        service.create_file_item(
            "board-1",
            "  Paper  ",
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content[:3], content[3:]),
        )
    )

    assert created.item_name == "Paper"
    assert created.directory_id is None
    assert created.item_category == (BoardCategory.ALL,)
    assert created.revision == "revision-1"

    with pytest.raises(ItemRevisionConflictError):
        service.update_item("board-1", created.item_id, "stale", item_name="Renamed")

    updated = service.update_item(
        "board-1",
        created.item_id,
        created.revision,
        item_name=" Renamed ",
        directory_id="dir-1",
        categories=[BoardCategory.REFERENCE, BoardCategory.DATA, BoardCategory.DATA],
    )
    assert updated.item_name == "Renamed"
    assert updated.directory_id == "dir-1"
    assert updated.item_category == (BoardCategory.DATA, BoardCategory.REFERENCE)
    assert updated.revision == "revision-2"

    with pytest.raises(ItemRevisionConflictError):
        service.delete_item("board-1", created.item_id, created.revision)
    service.delete_item("board-1", created.item_id, updated.revision)
    with pytest.raises(ItemNotFoundError):
        service.get_item("board-1", created.item_id)


def test_same_file_creates_items_in_two_boards_with_one_snip(tmp_path: Path) -> None:
    """相同文件可跨 Board 复用同一个全局 Snip。"""

    service, database, _, _ = _fixture(tmp_path)
    content = b"shared paper"
    first = asyncio.run(
        service.create_file_item(
            "board-1",
            "Paper 1",
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )
    second = asyncio.run(
        service.create_file_item(
            "board-2",
            "Paper 2",
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )

    with SQLiteUnitOfWork(database) as unit_of_work:
        first_item = unit_of_work.items.get_active("board-1", "dev123456", first.item_id)
        second_item = unit_of_work.items.get_active("board-2", "dev123456", second.item_id)
    assert first_item is not None and second_item is not None
    assert first_item.item_source_id == second_item.item_source_id


def test_invalid_directory_is_rejected_before_object_write(tmp_path: Path) -> None:
    """跨 Board 目录应在上传对象前被拒绝。"""

    service, _, storage, _ = _fixture(tmp_path)
    content = b"paper"
    object_key = f"snip/files/{_finger_print(content)}-paper.txt"

    with pytest.raises(DirectoryNotFoundError):
        asyncio.run(
            service.create_file_item(
                "board-1",
                "Paper",
                "paper.txt",
                _finger_print(content),
                len(content),
                _chunks(content),
                directory_id="root-2",
            )
        )

    assert not storage.exists(object_key)


@pytest.mark.parametrize(
    "categories",
    [[], [BoardCategory.ALL, BoardCategory.DATA], ["UNKNOWN"]],
)
def test_create_rejects_invalid_categories_before_object_write(
    tmp_path: Path,
    categories: list[BoardCategory | str],
) -> None:
    """无效分类必须在上传对象前被拒绝。"""

    service, _, storage, _ = _fixture(tmp_path)
    content = b"paper"
    object_key = f"snip/files/{_finger_print(content)}-paper.txt"

    with pytest.raises(InvalidItemRequestError):
        asyncio.run(
            service.create_file_item(
                "board-1",
                "Paper",
                "paper.txt",
                _finger_print(content),
                len(content),
                _chunks(content),
                categories=categories,
            )
        )

    assert not storage.exists(object_key)


def test_item_insert_failure_leaves_recoverable_orphan(
    tmp_path: Path,
) -> None:
    """最终事务失败留下的对象应可经扫描登记，并由重试恢复。"""

    service, database, storage, file_service = _fixture(tmp_path)
    first_content = b"first"
    asyncio.run(
        service.create_file_item(
            "board-1",
            "First",
            "first.txt",
            _finger_print(first_content),
            len(first_content),
            _chunks(first_content),
        )
    )
    conflicting_service = ItemService(
        lambda: SQLiteUnitOfWork(database),
        lambda: SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE"),
        file_service,
        id_factory=lambda: "item-1",
        revision_factory=lambda: "revision-conflict",
        clock=lambda: NOW,
    )
    second_content = b"second"
    second_key = f"snip/files/{_finger_print(second_content)}-second.txt"

    with pytest.raises(sqlite3.IntegrityError):
        asyncio.run(
            conflicting_service.create_file_item(
                "board-1",
                "Second",
                "second.txt",
                _finger_print(second_content),
                len(second_content),
                _chunks(second_content),
            )
        )

    assert storage.exists(second_key)
    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.snips.get_by_object_key(second_key) is None

    maintenance = SnipMaintenance(
        lambda: SQLiteUnitOfWork(database),
        lambda: SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE"),
        storage,
        grace_period_seconds=30,
        id_factory=lambda: "orphan-snip",
        clock=lambda: NOW,
    )
    maintenance.run_once()
    with SQLiteUnitOfWork(database) as unit_of_work:
        orphan = unit_of_work.snips.get_by_object_key(second_key)
    assert orphan is not None and orphan.status is SnipStatus.REVOKE

    recovered = asyncio.run(
        service.create_file_item(
            "board-1",
            "Recovered",
            "second.txt",
            _finger_print(second_content),
            len(second_content),
            _chunks(second_content),
        )
    )
    assert recovered.item_source_id == orphan.snip_id
    with SQLiteUnitOfWork(database) as unit_of_work:
        active = unit_of_work.snips.get(orphan.snip_id)
    assert active is not None and active.status is SnipStatus.ACTIVE
