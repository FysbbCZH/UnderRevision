"""对象优先 FileService 生命周期测试。"""

from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import pytest

from underrevision.board.file.errors import (
    FileIntegrityMismatchError,
    InvalidItemFileRequestError,
)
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
from underrevision.models.board.snip import Snip, SnipSource, SnipStatus, SnipType


NOW = datetime(2026, 9, 25, tzinfo=timezone.utc)


async def _chunks(*values: bytes):
    """按顺序提供异步上传分块。"""

    for value in values:
        yield value


def _finger_print(content: bytes) -> str:
    """计算测试内容的 SHA-256。"""

    return hashlib.sha256(content).hexdigest()


def _service(tmp_path: Path) -> tuple[FileService, SQLiteDB, LocalObjectStorage]:
    """创建含一个 Board 的文件服务。"""

    database = SQLiteDB(tmp_path / "file-service.db")
    initialize_board_schema(database)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(
            Board("board-1", "Board", "dev123456"),
            Directory("root-1", "~/", None, "board-1", "dev123456"),
            NOW.isoformat(),
        )
        unit_of_work.commit()
    storage = LocalObjectStorage(tmp_path / "objects")
    ids = iter(("snip-1", "snip-2", "snip-3"))
    service = FileService(
        lambda: SQLiteUnitOfWork(database),
        lambda: SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE"),
        storage,
        max_text_file_size=1024,
        id_factory=lambda: next(ids),
        clock=lambda: NOW,
    )
    return service, database, storage


def _converge(service: FileService, database: SQLiteDB, prepared):
    """在测试事务中收敛 Snip，模拟上层组合用例的最终提交。"""

    with SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE") as unit_of_work:
        snip = service.converge_snip(unit_of_work, prepared)
        unit_of_work.commit()
    return snip


def test_prepare_then_converge_creates_and_reuses_snip(tmp_path: Path) -> None:
    """对象准备不写 DB，外部事务收敛 Snip 后可复用同一记录。"""

    service, database, storage = _service(tmp_path)
    content = "本地论文".encode()
    fingerprint = _finger_print(content)

    prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            fingerprint,
            len(content),
            _chunks(content[:3], content[3:]),
        )
    )
    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.snips.get_by_object_key(
            prepared.context.object_key
        ) is None
    first = _converge(service, database, prepared)

    async def unexpected_body():
        raise AssertionError("完整对象不应重复读取上传体")
        yield b""

    duplicate_prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            fingerprint,
            len(content),
            unexpected_body(),
        )
    )
    duplicate = _converge(service, database, duplicate_prepared)

    assert duplicate.snip_id == first.snip_id
    assert first.status is SnipStatus.ACTIVE
    assert first.object_key == f"snip/files/{fingerprint}-paper.txt"
    assert storage.exists(first.object_key)


@pytest.mark.parametrize(
    ("file_name", "content"),
    [
        ("paper.pdf", b"%PDF-1.7\nbody"),
        ("paper.doc", bytes.fromhex("D0 CF 11 E0 A1 B1 1A E1") + b"body"),
        ("paper.docx", b"PK\x03\x04archive"),
    ],
)
def test_prepare_accepts_supported_binary_documents(
    tmp_path: Path,
    file_name: str,
    content: bytes,
) -> None:
    """PDF、DOC、DOCX 应复用同一对象优先上传生命周期。"""

    service, database, storage = _service(tmp_path)
    prepared = asyncio.run(
        service.prepare_file(
            file_name,
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )

    snip = _converge(service, database, prepared)

    assert snip.name == file_name
    assert b"".join(storage.open_read(snip.object_key)) == content


def test_prepare_rejects_invalid_existing_document_format(tmp_path: Path) -> None:
    """历史伪装对象不得在复用路径继续创建新 Item。"""

    service, database, storage = _service(tmp_path)
    content = b"legacy text"
    fingerprint = _finger_print(content)
    object_key = f"snip/files/{fingerprint}-paper.pdf"
    asyncio.run(
        storage.put_if_absent(
            object_key,
            _chunks(content),
            fingerprint,
            len(content),
            1024,
        )
    )
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.snips.add(
            Snip(
                "legacy-snip",
                SnipType.FILE,
                SnipSource.LOCAL,
                fingerprint,
                "paper.pdf",
                len(content),
                object_key,
                SnipStatus.ACTIVE,
                NOW,
            )
        )
        unit_of_work.commit()

    async def unexpected_body():
        raise AssertionError("既有对象格式校验不应读取重复请求体")
        yield b""

    with pytest.raises(InvalidItemFileRequestError):
        asyncio.run(
            service.prepare_file(
                "paper.pdf",
                fingerprint,
                len(content),
                unexpected_body(),
            )
        )


def test_complete_revoked_snip_is_recovered_without_reupload(tmp_path: Path) -> None:
    """REVOKE 对象完整时应直接恢复 ACTIVE，且不读取新请求体。"""

    service, database, _ = _service(tmp_path)
    content = b"paper"
    prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )
    active = _converge(service, database, prepared)
    with SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE") as unit_of_work:
        assert unit_of_work.snips.transition(
            active.snip_id,
            (SnipStatus.ACTIVE,),
            SnipStatus.REVOKE,
            NOW.isoformat(),
        )
        unit_of_work.commit()

    async def unexpected_body():
        raise AssertionError("完整 REVOKE 不应重复读取上传体")
        yield b""

    recovered_prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            _finger_print(content),
            len(content),
            unexpected_body(),
        )
    )
    recovered = _converge(service, database, recovered_prepared)

    assert recovered.snip_id == active.snip_id
    assert recovered.status is SnipStatus.ACTIVE


def test_corrupt_revoked_object_is_deleted_then_recreated(tmp_path: Path) -> None:
    """损坏的 REVOKE 必须先 DELETE，再通过全新上传创建新 Snip。"""

    service, database, storage = _service(tmp_path)
    content = b"paper"
    prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )
    first = _converge(service, database, prepared)
    with SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE") as unit_of_work:
        assert unit_of_work.snips.transition(
            first.snip_id,
            (SnipStatus.ACTIVE,),
            SnipStatus.REVOKE,
            NOW.isoformat(),
        )
        unit_of_work.commit()
    target = tmp_path / "objects" / first.object_key
    target.write_bytes(b"bad")

    recreated_prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )
    recreated = _converge(service, database, recreated_prepared)

    with SQLiteUnitOfWork(database) as unit_of_work:
        old = unit_of_work.snips.get(first.snip_id, include_deleted=True)
    assert old is not None and old.status is SnipStatus.DELETE
    assert recreated.snip_id != first.snip_id
    assert storage.stat(recreated.object_key).finger_print == _finger_print(content)


def test_integrity_failure_does_not_create_object_or_snip(tmp_path: Path) -> None:
    """内容与声明不一致时不得留下正式对象或 Snip。"""

    service, database, storage = _service(tmp_path)
    declared = b"expected"
    object_key = f"snip/files/{_finger_print(declared)}-paper.txt"

    with pytest.raises(FileIntegrityMismatchError):
        asyncio.run(
            service.prepare_file(
                "paper.txt",
                _finger_print(declared),
                len(declared),
                _chunks(b"different"),
            )
        )

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.snips.get_by_object_key(object_key) is None
    assert not storage.exists(object_key)


def test_prepared_object_remains_orphan_until_external_commit(tmp_path: Path) -> None:
    """对象准备成功后可以暂时无 Snip，并由后续事务完成收敛。"""

    service, database, storage = _service(tmp_path)
    content = b"retry"
    prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )
    key = f"snip/files/{_finger_print(content)}-paper.txt"
    assert storage.exists(key)
    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.snips.get_by_object_key(key) is None

    snip = _converge(service, database, prepared)
    assert snip.status is SnipStatus.ACTIVE


def test_download_requires_active_item_and_active_object(tmp_path: Path) -> None:
    """下载只允许 ACTIVE Item 引用的完整 ACTIVE Snip。"""

    service, database, _ = _service(tmp_path)
    content = b"plain text"
    prepared = asyncio.run(
        service.prepare_file(
            "paper.txt",
            _finger_print(content),
            len(content),
            _chunks(content),
        )
    )
    active = _converge(service, database, prepared)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.items.add(
            Item(
                "item-1",
                "Paper",
                ItemSourceType.SNIP,
                active.snip_id,
                (BoardCategory.ALL,),
                "root-1",
                "board-1",
                "dev123456",
                ItemStatus.ACTIVE,
                "revision-1",
            ),
            NOW.isoformat(),
        )
        unit_of_work.commit()

    snip, chunks = service.download_item("board-1", "item-1")
    assert snip.snip_id == active.snip_id
    assert b"".join(chunks) == content


@pytest.mark.parametrize(
    ("file_name", "fingerprint", "size"),
    [
        ("../paper.txt", "a" * 64, 1),
        ("paper.txt", "A" * 64, 1),
        ("paper.txt", "a" * 64, 1025),
        ("paper.txt", "a" * 64, -1),
    ],
)
def test_upload_rejects_invalid_metadata(
    tmp_path: Path,
    file_name: str,
    fingerprint: str,
    size: int,
) -> None:
    """危险文件名、非规范指纹和越界大小必须在落盘前拒绝。"""

    service, _, _ = _service(tmp_path)

    with pytest.raises(InvalidItemFileRequestError):
        asyncio.run(
            service.prepare_file(
                file_name,
                fingerprint,
                size,
                _chunks(b"x"),
            )
        )
