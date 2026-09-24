"""对象存储端口及稳定错误。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterable, Iterator
from dataclasses import dataclass


class ObjectStorageError(Exception):
    """对象存储操作失败。"""


class InvalidObjectKeyError(ObjectStorageError):
    """object key 不安全或不合法。"""


class ObjectIntegrityError(ObjectStorageError):
    """对象内容与声明的大小、指纹或文本类型不一致。"""


class ObjectContentTypeError(ObjectIntegrityError):
    """对象内容不是当前 MVP 支持的 UTF-8 文本。"""


class ObjectAlreadyExistsError(ObjectStorageError):
    """目标 key 已存在不同内容，不能覆盖。"""


class ObjectNotFoundError(ObjectStorageError):
    """对象不存在。"""


@dataclass(frozen=True, slots=True)
class StoredObjectMetadata:
    """对象存储返回的不可变元数据。"""

    object_key: str
    size: int
    finger_print: str


@dataclass(frozen=True, slots=True)
class StoredObjectEntry:
    """对象枚举返回的轻量条目，不在枚举阶段计算内容指纹。"""

    object_key: str
    size: int


@dataclass(frozen=True, slots=True)
class ObjectWriteResult:
    """原子提交结果，区分本请求创建与复用既有对象。"""

    metadata: StoredObjectMetadata
    created: bool


class ObjectStorageBase(ABC):
    """不同 Blob provider 必须实现的统一端口。"""

    @abstractmethod
    async def put_if_absent(
        self,
        object_key: str,
        chunks: AsyncIterable[bytes],
        expected_fingerprint: str,
        expected_size: int,
        max_size: int,
    ) -> ObjectWriteResult:
        """流式写入并以不覆盖语义原子提交不可变对象。"""

    @abstractmethod
    def open_read(self, object_key: str) -> Iterator[bytes]:
        """按块读取对象；对象不存在时抛出稳定异常。"""

    @abstractmethod
    def stat(self, object_key: str) -> StoredObjectMetadata:
        """读取对象大小和 SHA-256。"""

    @abstractmethod
    def list_objects(self, prefix: str) -> Iterator[StoredObjectEntry]:
        """惰性枚举指定安全前缀下的最终普通对象。"""

    @abstractmethod
    def exists(self, object_key: str) -> bool:
        """判断对象是否存在。"""

    @abstractmethod
    def delete(self, object_key: str) -> None:
        """幂等删除对象。"""
