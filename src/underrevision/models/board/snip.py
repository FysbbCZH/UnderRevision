"""文件实体记录 Snip 的领域模型。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SnipType(StrEnum):
    """Snip 所记录的实体类型。"""

    FILE = "FILE"


class SnipSource(StrEnum):
    """Snip 的来源。"""

    LOCAL = "LOCAL"


class SnipStatus(StrEnum):
    """Snip 与物理对象的一致性状态。"""

    PENDING = "PENDING"
    ACTIVE = "ACTIVE"
    REVOKE = "REVOKE"
    DELETE = "DELETE"


@dataclass(frozen=True, slots=True)
class Snip:
    """记录一个可被多个 Board Item 引用的不可变文件对象。"""

    snip_id: str
    type: SnipType
    source: SnipSource
    finger_print: str
    name: str
    size: int
    object_key: str
    status: SnipStatus
    update_at: datetime
