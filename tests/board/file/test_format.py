"""文档格式流式校验测试。"""

from __future__ import annotations

import asyncio

import pytest

from underrevision.board.file.errors import InvalidItemFileRequestError
from underrevision.board.file.format import (
    content_type_for_file_name,
    validate_stored_chunks,
    validate_upload_chunks,
)


async def _chunks(*values: bytes):
    """按给定顺序提供上传分块。"""

    for value in values:
        yield value


def _validated(file_name: str, *chunks: bytes) -> bytes:
    """收集通过校验器原样转发的测试内容。"""

    async def collect() -> bytes:
        return b"".join(
            [chunk async for chunk in validate_upload_chunks(file_name, _chunks(*chunks))]
        )

    return asyncio.run(collect())


@pytest.mark.parametrize(
    ("file_name", "chunks", "expected_type"),
    [
        ("paper.PDF", (b"%P", b"DF-1.7\nbody"), "application/pdf"),
        (
            "paper.doc",
            (bytes.fromhex("D0 CF"), bytes.fromhex("11 E0 A1 B1 1A E1") + b"body"),
            "application/msword",
        ),
        (
            "paper.DOCX",
            (b"P", b"K\x03\x04archive"),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    ],
)
def test_binary_document_signatures_cross_chunk_boundaries(
    file_name: str,
    chunks: tuple[bytes, ...],
    expected_type: str,
) -> None:
    """保留扩展名应忽略大小写，并支持签名跨分块。"""

    assert _validated(file_name, *chunks) == b"".join(chunks)
    assert content_type_for_file_name(file_name) == expected_type


def test_text_validation_supports_bom_unicode_and_empty_files() -> None:
    """非保留扩展名继续使用严格 UTF-8，并兼容 BOM 与空文件。"""

    content = b"\xef\xbb\xbf" + "论文".encode()

    assert _validated("paper.md", content[:4], content[4:]) == content
    assert _validated("empty.txt") == b""
    assert content_type_for_file_name("source.py") == "text/plain; charset=utf-8"


@pytest.mark.parametrize(
    ("file_name", "chunks"),
    [
        ("paper.txt", (b"valid", b"\xff")),
        ("paper.pdf", (b"plain text",)),
        ("paper.doc", (bytes.fromhex("D0 CF 11"),)),
        ("paper.docx", (b"PK\x05\x06",)),
        ("binary.bin", (b"\x89PNG\r\n\x1a\n",)),
    ],
)
def test_invalid_or_unsupported_content_is_rejected(
    file_name: str,
    chunks: tuple[bytes, ...],
) -> None:
    """格式伪装、截断签名和任意二进制不得绕过文件领域。"""

    with pytest.raises(InvalidItemFileRequestError):
        _validated(file_name, *chunks)


def test_existing_object_uses_the_same_format_rules() -> None:
    """既有对象复用必须重新校验实际对象，而不是读取重复请求体。"""

    validate_stored_chunks("paper.pdf", (b"%PDF-1.7\n",))

    with pytest.raises(InvalidItemFileRequestError):
        validate_stored_chunks("paper.pdf", (b"legacy text",))
