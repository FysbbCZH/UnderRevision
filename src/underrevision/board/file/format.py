"""本地文档格式分类、流式校验与下载媒体类型。"""

from __future__ import annotations

import codecs
from collections.abc import AsyncIterable, AsyncIterator, Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import PurePath

from underrevision.board.file.errors import InvalidItemFileRequestError


class DocumentFormat(StrEnum):
    """当前文件领域支持的确定性文档格式。"""

    TEXT = "TEXT"
    PDF = "PDF"
    DOC = "DOC"
    DOCX = "DOCX"


@dataclass(frozen=True, slots=True)
class DocumentFormatProfile:
    """集中描述一种文档格式的校验签名和下载媒体类型。"""

    document_format: DocumentFormat
    media_type: str
    signature: bytes | None


TEXT_PROFILE = DocumentFormatProfile(
    DocumentFormat.TEXT,
    "text/plain; charset=utf-8",
    None,
)
_BINARY_PROFILES = {
    ".pdf": DocumentFormatProfile(DocumentFormat.PDF, "application/pdf", b"%PDF-"),
    ".doc": DocumentFormatProfile(
        DocumentFormat.DOC,
        "application/msword",
        bytes.fromhex("D0 CF 11 E0 A1 B1 1A E1"),
    ),
    ".docx": DocumentFormatProfile(
        DocumentFormat.DOCX,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        b"PK\x03\x04",
    ),
}


def resolve_document_format(file_name: str) -> DocumentFormatProfile:
    """按保留扩展名选择二进制格式，其余文件保持 UTF-8 文本规则。"""

    return _BINARY_PROFILES.get(PurePath(file_name).suffix.lower(), TEXT_PROFILE)


def content_type_for_file_name(file_name: str) -> str:
    """返回已通过文件领域校验的文件应使用的下载媒体类型。"""

    return resolve_document_format(file_name).media_type


async def validate_upload_chunks(
    file_name: str,
    chunks: AsyncIterable[bytes],
) -> AsyncIterator[bytes]:
    """校验上传流并原样转发分块，不缓存完整文件。"""

    validator = _DocumentStreamValidator(resolve_document_format(file_name))
    async for chunk in chunks:
        validator.feed(chunk)
        yield chunk
    validator.finish()


def validate_stored_chunks(file_name: str, chunks: Iterable[bytes]) -> None:
    """复核既有对象格式，避免历史伪装对象继续创建新 Item。"""

    validator = _DocumentStreamValidator(resolve_document_format(file_name))
    for chunk in chunks:
        validator.feed(chunk)
    validator.finish()


class _DocumentStreamValidator:
    """维护单次流式校验状态，不承担正文解析或完整格式认证。"""

    def __init__(self, profile: DocumentFormatProfile) -> None:
        """为文本建立增量解码器，为二进制格式保留固定长度首部。"""

        self._profile = profile
        self._prefix = bytearray()
        self._decoder = (
            codecs.getincrementaldecoder("utf-8-sig")("strict")
            if profile.document_format is DocumentFormat.TEXT
            else None
        )

    def feed(self, chunk: bytes) -> None:
        """消费一个分块，并尽早拒绝类型或格式不匹配。"""

        if not isinstance(chunk, bytes):
            raise InvalidItemFileRequestError("上传分块必须是 bytes")
        if self._decoder is not None:
            try:
                self._decoder.decode(chunk, final=False)
            except UnicodeDecodeError as error:
                raise InvalidItemFileRequestError("文件内容不是 UTF-8 文本") from error
            return

        signature = self._profile.signature
        if signature is None or len(self._prefix) >= len(signature):
            return
        missing = len(signature) - len(self._prefix)
        self._prefix.extend(chunk[:missing])
        if len(self._prefix) == len(signature) and self._prefix != signature:
            self._raise_signature_error()

    def finish(self) -> None:
        """在流结束时检查 UTF-8 尾部或被截断的二进制签名。"""

        if self._decoder is not None:
            try:
                self._decoder.decode(b"", final=True)
            except UnicodeDecodeError as error:
                raise InvalidItemFileRequestError(
                    "文件内容不是完整的 UTF-8 文本"
                ) from error
            return

        signature = self._profile.signature
        if signature is not None and bytes(self._prefix) != signature:
            self._raise_signature_error()

    def _raise_signature_error(self) -> None:
        """使用稳定、可读但不泄漏对象路径的格式错误。"""

        raise InvalidItemFileRequestError(
            f"文件内容不是有效的 {self._profile.document_format.value} 文档"
        )
