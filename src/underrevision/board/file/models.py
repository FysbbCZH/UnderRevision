"""文件管理操作上下文。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Operation(StrEnum):
    """当前允许的文件操作。"""

    UPLOAD = "UPLOAD"
    DOWNLOAD = "DOWNLOAD"
    DELETE = "DELETE"


@dataclass(frozen=True, slots=True)
class FileManageContext:
    """封装一次不可变文件管理操作需要的稳定元数据。"""

    file_name: str
    object_key: str
    finger_print: str
    creator_id: str
    operation: Operation
    version: str = "1"


@dataclass(frozen=True, slots=True)
class PreparedFile:
    """表示已经在对象存储中完整就绪、等待数据库收敛的文件。"""

    context: FileManageContext
    size: int
