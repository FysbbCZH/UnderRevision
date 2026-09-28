"""本地对象存储测试。"""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path

import pytest

from underrevision.board.file.persistence.local.object_storage import LocalObjectStorage
from underrevision.board.file.ports.object_storage import (
    InvalidObjectKeyError,
    ObjectAlreadyExistsError,
    ObjectIntegrityError,
    ObjectNotFoundError,
)


async def _chunks(*values: bytes):
    """按给定顺序生成异步上传分块。"""

    for value in values:
        yield value


def _finger_print(content: bytes) -> str:
    """计算测试内容的 SHA-256。"""

    return hashlib.sha256(content).hexdigest()


def test_put_stat_read_and_idempotent_delete(tmp_path: Path) -> None:
    """完整写入后应可读取元数据，并允许重复删除。"""

    storage = LocalObjectStorage(tmp_path / "objects")
    content = "论文内容".encode()
    key = "snip/files/hash-paper.txt"

    result = asyncio.run(
        storage.put_if_absent(
            key,
            _chunks(content[:4], content[4:]),
            _finger_print(content),
            len(content),
            1024,
        )
    )

    assert result.created
    assert result.metadata.size == len(content)
    assert result.metadata.finger_print == _finger_print(content)
    assert storage.stat(key) == result.metadata
    assert b"".join(storage.open_read(key)) == content
    storage.delete(key)
    storage.delete(key)
    assert not storage.exists(key)


@pytest.mark.parametrize(
    "key",
    [
        "",
        "/absolute/file.txt",
        "../outside.txt",
        "boards/../../outside.txt",
        "boards\\outside.txt",
        "snip/file\\n.txt",
    ],
)
def test_object_key_must_stay_inside_root(tmp_path: Path, key: str) -> None:
    """危险 object key 必须在任何文件操作前被拒绝。"""

    storage = LocalObjectStorage(tmp_path / "objects")

    with pytest.raises(InvalidObjectKeyError):
        storage.exists(key)


def test_put_accepts_opaque_binary_blob(tmp_path: Path) -> None:
    """对象存储只处理 Blob，不承担文件领域的格式判断。"""

    storage = LocalObjectStorage(tmp_path / "objects")
    content = b"\xff\x00\x89PNG"
    key = "snip/files/hash-binary.bin"

    result = asyncio.run(
        storage.put_if_absent(
            key,
            _chunks(content),
            _finger_print(content),
            len(content),
            1024,
        )
    )

    assert result.created
    assert b"".join(storage.open_read(key)) == content


def test_put_rejects_size_and_hash_mismatch(tmp_path: Path) -> None:
    """大小或指纹不匹配时不能留下对象或临时文件。"""

    storage_root = tmp_path / "objects"
    storage = LocalObjectStorage(storage_root)
    key = "snip/files/hash-paper.txt"

    with pytest.raises(ObjectIntegrityError):
        asyncio.run(
            storage.put_if_absent(
                key,
                _chunks(b"text"),
                _finger_print(b"text"),
                3,
                1024,
            )
        )
    with pytest.raises(ObjectIntegrityError):
        asyncio.run(storage.put_if_absent(key, _chunks(b"text"), "0" * 64, 4, 1024))

    assert not storage.exists(key)
    assert list(storage_root.rglob("*.part")) == []


def test_put_does_not_overwrite_different_existing_content(tmp_path: Path) -> None:
    """同 key 已存在不同内容时必须拒绝覆盖。"""

    storage = LocalObjectStorage(tmp_path / "objects")
    key = "snip/files/hash-paper.txt"
    target = tmp_path / "objects" / key
    target.parent.mkdir(parents=True)
    target.write_bytes(b"old")

    with pytest.raises(ObjectAlreadyExistsError):
        asyncio.run(
            storage.put_if_absent(
                key,
                _chunks(b"new"),
                _finger_print(b"new"),
                3,
                1024,
            )
        )
    assert target.read_bytes() == b"old"


def test_missing_object_raises_stable_error(tmp_path: Path) -> None:
    """读取或 stat 缺失对象时应使用稳定异常。"""

    storage = LocalObjectStorage(tmp_path / "objects")

    with pytest.raises(ObjectNotFoundError):
        storage.stat("snip/files/missing.txt")
    with pytest.raises(ObjectNotFoundError):
        b"".join(storage.open_read("snip/files/missing.txt"))


def test_concurrent_put_has_one_atomic_winner(tmp_path: Path) -> None:
    """同一 key 并发提交时只能有一个创建者，其余请求复用完整对象。"""

    storage = LocalObjectStorage(tmp_path / "objects")
    content = b"same content"
    key = f"snip/files/{_finger_print(content)}-paper.txt"

    async def upload_twice():
        return await asyncio.gather(
            storage.put_if_absent(
                key,
                _chunks(content),
                _finger_print(content),
                len(content),
                1024,
            ),
            storage.put_if_absent(
                key,
                _chunks(content),
                _finger_print(content),
                len(content),
                1024,
            ),
        )

    results = asyncio.run(upload_twice())

    assert sorted(result.created for result in results) == [False, True]
    assert all(result.metadata == storage.stat(key) for result in results)


def test_list_objects_is_prefix_scoped_and_skips_temporary_files(
    tmp_path: Path,
) -> None:
    """枚举只能返回托管前缀内已经提交的普通最终对象。"""

    storage_root = tmp_path / "objects"
    storage = LocalObjectStorage(storage_root)
    managed = storage_root / "snip" / "files"
    managed.mkdir(parents=True)
    (managed / "b-final.txt").write_bytes(b"bb")
    (managed / "a-final.txt").write_bytes(b"a")
    (managed / ".upload-stale.part").write_bytes(b"temporary")
    legacy = storage_root / "boards" / "board-1" / "snip" / "files"
    legacy.mkdir(parents=True)
    (legacy / "legacy.txt").write_bytes(b"legacy")

    entries = list(storage.list_objects("snip/files"))

    assert [entry.object_key for entry in entries] == [
        "snip/files/a-final.txt",
        "snip/files/b-final.txt",
    ]
    assert [entry.size for entry in entries] == [1, 2]
