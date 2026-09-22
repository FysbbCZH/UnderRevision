"""Board 聚合的业务编排服务。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Protocol, Self
from uuid import uuid4

from underrevision.auth import DEV_USER, UserIdentity
from underrevision.board.errors import (
    BoardNotEmptyError,
    BoardNotFoundError,
    InvalidBoardNameError,
)
from underrevision.board.models import Board, BoardRecord, Directory
from underrevision.persistence.repository import BoardRepository


MIN_BOARD_NAME_LENGTH = 1
MAX_BOARD_NAME_LENGTH = 200
ROOT_DIRECTORY_NAME = "/"


class BoardUnitOfWork(Protocol):
    """Board service 所需的最小事务协议。"""

    boards: BoardRepository

    def __enter__(self) -> Self:
        """进入事务上下文。"""

    def __exit__(self, exc_type: object, exc_value: object, traceback: object) -> None:
        """离开事务上下文并按状态提交或回滚。"""

    def commit(self) -> None:
        """提交事务。"""


class BoardService:
    """实现 Board 创建、查询、改名和安全删除规则。"""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], BoardUnitOfWork],
        current_user: UserIdentity = DEV_USER,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """注入事务、用户、ID 与时钟依赖，便于隔离测试。"""

        self._unit_of_work_factory = unit_of_work_factory
        self._current_user = current_user
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def create_board(self, board_name: str) -> BoardRecord:
        """创建 Board 及唯一根目录，并在成功后返回聚合信息。"""

        normalized_name = _normalize_board_name(board_name)
        board = Board(
            board_id=self._id_factory(),
            board_name=normalized_name,
            creator_id=self._current_user.user_id,
        )
        root_directory = Directory(
            directory_id=self._id_factory(),
            directory_name=ROOT_DIRECTORY_NAME,
            parent_directory_id=None,
            board_id=board.board_id,
            creator_id=board.creator_id,
        )
        timestamp = _format_timestamp(self._clock())

        with self._unit_of_work_factory() as unit_of_work:
            unit_of_work.boards.add(board, root_directory, timestamp)
            unit_of_work.commit()

        return BoardRecord(board=board, root_directory_id=root_directory.directory_id)

    def list_boards(self) -> list[BoardRecord]:
        """查询当前 MVP 用户创建的全部 Board。"""

        with self._unit_of_work_factory() as unit_of_work:
            return unit_of_work.boards.list_all(self._current_user.user_id)

    def get_board(self, board_id: str) -> BoardRecord:
        """查询当前用户的单个 Board，不可见记录按不存在处理。"""

        with self._unit_of_work_factory() as unit_of_work:
            record = unit_of_work.boards.get(board_id, self._current_user.user_id)
        if record is None:
            raise BoardNotFoundError("Board 不存在")
        return record

    def rename_board(self, board_id: str, board_name: str) -> BoardRecord:
        """只修改 Board 名称并返回更新后的聚合。"""

        normalized_name = _normalize_board_name(board_name)
        timestamp = _format_timestamp(self._clock())
        with self._unit_of_work_factory() as unit_of_work:
            record = unit_of_work.boards.update_name(
                board_id,
                self._current_user.user_id,
                normalized_name,
                timestamp,
            )
            if record is None:
                raise BoardNotFoundError("Board 不存在")
            unit_of_work.commit()
        return record

    def delete_board(self, board_id: str) -> None:
        """删除空 Board；存在额外目录时拒绝并整体回滚。"""

        with self._unit_of_work_factory() as unit_of_work:
            record = unit_of_work.boards.get(board_id, self._current_user.user_id)
            if record is None:
                raise BoardNotFoundError("Board 不存在")

            # 当前仅能识别目录内容；后续新增 Item 等实体时必须扩展此检查。
            if unit_of_work.boards.has_non_root_directories(board_id):
                raise BoardNotEmptyError("Board 不是空的，不能删除")
            if not unit_of_work.boards.delete(board_id, self._current_user.user_id):
                raise BoardNotFoundError("Board 不存在")
            unit_of_work.commit()


def _normalize_board_name(board_name: str) -> str:
    """去除首尾空白并验证 Board 名称长度。"""

    if not isinstance(board_name, str):
        raise InvalidBoardNameError("Board 名称必须是字符串")
    normalized = board_name.strip()
    if not MIN_BOARD_NAME_LENGTH <= len(normalized) <= MAX_BOARD_NAME_LENGTH:
        raise InvalidBoardNameError(
            f"Board 名称长度必须在 {MIN_BOARD_NAME_LENGTH} 到 "
            f"{MAX_BOARD_NAME_LENGTH} 个字符之间"
        )
    return normalized


def _format_timestamp(value: datetime) -> str:
    """将任意 datetime 统一转换为秒精度 UTC ISO 8601。"""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).replace(microsecond=0).isoformat()

