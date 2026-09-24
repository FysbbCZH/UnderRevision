"""DATA_ROOT 内的安全本地对象存储实现。"""

from __future__ import annotations

import asyncio
import codecs
import hashlib
import os
import tempfile
from collections.abc import AsyncIterable, Iterator
from pathlib import Path, PurePosixPath

from underrevision.board.file.ports.object_storage import (
    InvalidObjectKeyError,
    ObjectAlreadyExistsError,
    ObjectContentTypeError,
    ObjectIntegrityError,
    ObjectNotFoundError,
    ObjectWriteResult,
    ObjectStorageBase,
    StoredObjectEntry,
    StoredObjectMetadata,
)
from underrevision.observability.ports import EventLogger, safe_record_event


READ_CHUNK_SIZE = 64 * 1024


class LocalObjectStorage(ObjectStorageBase):
    """以临时文件加原子重命名持久化本地 Blob。"""

    def __init__(
        self,
        root: Path,
        event_logger: EventLogger | None = None,
        user_id: str = "system",
    ) -> None:
        """绑定并创建经过规范化的对象存储根目录。"""

        self._root = root.resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        self._event_logger = event_logger
        self._user_id = user_id

    async def put_if_absent(
        self,
        object_key: str,
        chunks: AsyncIterable[bytes],
        expected_fingerprint: str,
        expected_size: int,
        max_size: int,
    ) -> ObjectWriteResult:
        """流式写入 UTF-8 文本，校验后以硬链接原子首胜提交。"""

        target = self._resolve_key(object_key)
        self._record("object_storage.put.started", {"object_key": object_key})
        await asyncio.to_thread(target.parent.mkdir, parents=True, exist_ok=True)
        self._ensure_no_symlink_escape(target.parent)
        file_descriptor, temporary_name = tempfile.mkstemp(
            prefix=".upload-",
            suffix=".part",
            dir=target.parent,
        )
        temporary_path = Path(temporary_name)
        digest = hashlib.sha256()
        size = 0
        decoder = codecs.getincrementaldecoder("utf-8-sig")("strict")
        try:
            with os.fdopen(file_descriptor, "wb") as output:
                async for chunk in chunks:
                    if not isinstance(chunk, bytes):
                        raise ObjectIntegrityError("上传分块必须是 bytes")
                    size += len(chunk)
                    if size > max_size:
                        raise ObjectIntegrityError("文件超过允许的大小")
                    digest.update(chunk)
                    try:
                        decoder.decode(chunk, final=False)
                    except UnicodeDecodeError as error:
                        raise ObjectContentTypeError("文件内容不是 UTF-8 文本") from error
                    await asyncio.to_thread(output.write, chunk)
                try:
                    decoder.decode(b"", final=True)
                except UnicodeDecodeError as error:
                    raise ObjectContentTypeError(
                        "文件内容不是完整的 UTF-8 文本"
                    ) from error
                await asyncio.to_thread(output.flush)
                await asyncio.to_thread(os.fsync, output.fileno())

            actual_fingerprint = digest.hexdigest()
            if size != expected_size or actual_fingerprint != expected_fingerprint:
                raise ObjectIntegrityError("上传内容与声明的大小或指纹不一致")
            metadata = StoredObjectMetadata(object_key, size, actual_fingerprint)
            created = await asyncio.to_thread(
                self._install_if_absent,
                temporary_path,
                target,
            )
            if not created:
                existing = self.stat(object_key)
                if existing != metadata:
                    raise ObjectAlreadyExistsError(
                        "目标 object key 已存在不同内容"
                    )
                metadata = existing
            result = ObjectWriteResult(metadata=metadata, created=created)
            temporary_path.unlink(missing_ok=True)
            self._record("object_storage.put.succeeded", result)
            return result
        except BaseException:
            temporary_path.unlink(missing_ok=True)
            self._record(
                "object_storage.put.failed",
                {"object_key": object_key},
                "OBJECT_STORAGE_ERROR",
            )
            raise

    def open_read(self, object_key: str) -> Iterator[bytes]:
        """惰性读取对象，避免把完整文件加载到内存。"""

        target = self._existing_file(object_key)
        self._record("object_storage.read.started", {"object_key": object_key})
        try:
            with target.open("rb") as source:
                while chunk := source.read(READ_CHUNK_SIZE):
                    yield chunk
        except BaseException:
            self._record(
                "object_storage.read.failed",
                {"object_key": object_key},
                "OBJECT_STORAGE_ERROR",
            )
            raise
        self._record("object_storage.read.succeeded", {"object_key": object_key})

    def stat(self, object_key: str) -> StoredObjectMetadata:
        """计算并返回对象当前大小和 SHA-256。"""

        target = self._existing_file(object_key)
        digest = hashlib.sha256()
        size = 0
        with target.open("rb") as source:
            while chunk := source.read(READ_CHUNK_SIZE):
                size += len(chunk)
                digest.update(chunk)
        metadata = StoredObjectMetadata(object_key, size, digest.hexdigest())
        self._record("object_storage.stat.succeeded", metadata)
        return metadata

    def list_objects(self, prefix: str) -> Iterator[StoredObjectEntry]:
        """惰性枚举前缀中的普通最终文件，跳过临时文件和符号链接。"""

        prefix_path = self._resolve_key(prefix)
        if not prefix_path.exists():
            return
        if not prefix_path.is_dir() or prefix_path.is_symlink():
            raise InvalidObjectKeyError("对象前缀必须指向普通目录")

        for directory, names, file_names in os.walk(prefix_path, followlinks=False):
            directory_path = Path(directory)
            # 原地过滤符号链接目录，确保 os.walk 不进入未知挂载点。
            names[:] = sorted(
                name
                for name in names
                if not (directory_path / name).is_symlink()
            )
            for file_name in sorted(file_names):
                if file_name.startswith(".upload-") and file_name.endswith(".part"):
                    continue
                candidate = directory_path / file_name
                if candidate.is_symlink() or not candidate.is_file():
                    continue
                try:
                    size = candidate.stat().st_size
                except FileNotFoundError:
                    # 并发删除属于正常维护竞争，下轮枚举会重新收敛。
                    continue
                object_key = candidate.relative_to(self._root).as_posix()
                yield StoredObjectEntry(object_key=object_key, size=size)

    def exists(self, object_key: str) -> bool:
        """仅把位于根目录内的普通文件视为存在。"""

        target = self._resolve_key(object_key)
        return target.is_file()

    def delete(self, object_key: str) -> None:
        """幂等删除对象，不递归删除目录。"""

        target = self._resolve_key(object_key)
        if target.exists() and not target.is_file():
            raise InvalidObjectKeyError("object key 没有指向普通文件")
        target.unlink(missing_ok=True)
        self._record("object_storage.delete.succeeded", {"object_key": object_key})

    def _record(
        self,
        event_code: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """以 fail-open 方式记录对象存储元数据操作。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._user_id,
            domain_model,
            error_code,
        )

    @staticmethod
    def _install_if_absent(temporary_path: Path, target: Path) -> bool:
        """用同文件系统硬链接原子安装对象，绝不覆盖既有目标。"""

        try:
            os.link(temporary_path, target, follow_symlinks=False)
        except FileExistsError:
            return False
        else:
            temporary_path.unlink(missing_ok=True)
            return True

    def _existing_file(self, object_key: str) -> Path:
        """解析并要求 object key 指向现有普通文件。"""

        target = self._resolve_key(object_key)
        if not target.is_file():
            raise ObjectNotFoundError("对象不存在")
        return target

    def _resolve_key(self, object_key: str) -> Path:
        """把 POSIX object key 安全映射到存储根目录。"""

        if not isinstance(object_key, str) or not object_key:
            raise InvalidObjectKeyError("object key 不能为空")
        if "\\" in object_key or any(ord(character) < 32 for character in object_key):
            raise InvalidObjectKeyError("object key 包含非法字符")
        pure_key = PurePosixPath(object_key)
        if pure_key.is_absolute() or any(
            part in {"", ".", ".."} for part in pure_key.parts
        ):
            raise InvalidObjectKeyError("object key 必须是安全相对路径")
        target = (self._root / Path(*pure_key.parts)).resolve(strict=False)
        if target == self._root or not target.is_relative_to(self._root):
            raise InvalidObjectKeyError("object key 逃逸对象存储根目录")
        return target

    def _ensure_no_symlink_escape(self, directory: Path) -> None:
        """拒绝目标父目录通过符号链接跳出存储根。"""

        resolved = directory.resolve(strict=False)
        if resolved == self._root or resolved.is_relative_to(self._root):
            return
        raise InvalidObjectKeyError("目标目录逃逸对象存储根目录")
