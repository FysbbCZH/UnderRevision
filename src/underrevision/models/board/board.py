"""Board 聚合相关的领域模型。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Board:
    """承载用户项目的基本业务单元。"""

    board_id: str
    board_name: str
    creator_id: str


@dataclass(frozen=True, slots=True)
class BoardRecord:
    """组合 Board 与根目录标识的查询结果。"""

    board: Board
    root_directory_id: str
