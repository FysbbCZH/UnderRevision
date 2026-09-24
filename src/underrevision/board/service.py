"""Board 聚合的业务编排服务。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from uuid import uuid4

from underrevision.auth.mock import DEV_USER
from underrevision.board.errors import (
    BoardError,
    BoardNotEmptyError,
    BoardNotFoundError,
    InvalidBoardNameError,
)
from underrevision.board.ports.unit_of_work import BoardUnitOfWork
from underrevision.models.auth import UserIdentity
from underrevision.models.board.board import Board, BoardRecord
from underrevision.models.board.directory import Directory
from underrevision.observability.context import trace_scope
from underrevision.observability.ports import EventLogger, safe_record_event


MIN_BOARD_NAME_LENGTH = 1
MAX_BOARD_NAME_LENGTH = 200
ROOT_DIRECTORY_NAME = "~/"


class BoardService:
    """实现 Board 创建、查询、改名和安全删除规则。"""

    def __init__(
        self,
        unit_of_work_factory: Callable[[], BoardUnitOfWork],
        current_user: UserIdentity = DEV_USER,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
        event_logger: EventLogger | None = None,
        mutation_unit_of_work_factory: Callable[[], BoardUnitOfWork] | None = None,
    ) -> None:
        """注入事务、身份、可测试基础能力和事件记录端口。"""

        self._unit_of_work_factory = unit_of_work_factory
        self._mutation_unit_of_work_factory = (
            mutation_unit_of_work_factory or unit_of_work_factory
        )
        self._current_user = current_user
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._event_logger = event_logger

    def create_board(self, board_name: str) -> BoardRecord:
        """创建 Board 及唯一根目录，并在成功后返回聚合信息。"""

        source_model = {"board_name": board_name}
        with trace_scope():
            self._record("board.create.started", source_model)
            try:
                normalized_name = _normalize_board_name(board_name)
                board = Board(
                    board_id=self._id_factory(),
                    board_name=normalized_name,
                    creator_id=self._current_user.user_id,
                )
                root_directory = Directory(
                    dir_id=self._id_factory(),
                    dir_name=ROOT_DIRECTORY_NAME,
                    parent_id=None,
                    board_id=board.board_id,
                    creator_id=board.creator_id,
                )
                timestamp = _format_timestamp(self._clock())

                with self._mutation_unit_of_work_factory() as unit_of_work:
                    unit_of_work.boards.add(board, root_directory, timestamp)
                    unit_of_work.commit()

                record = BoardRecord(
                    board=board,
                    root_directory_id=root_directory.dir_id,
                )
            except Exception as error:
                self._record_failure("board.create.failed", source_model, error)
                raise

            self._record("board.create.succeeded", record)
            return record

    def list_boards(self) -> list[BoardRecord]:
        """查询当前 MVP 用户创建的全部 Board。"""

        with trace_scope():
            self._record("board.list.started", [])
            try:
                with self._unit_of_work_factory() as unit_of_work:
                    records = unit_of_work.boards.list_all(
                        self._current_user.user_id
                    )
            except Exception as error:
                self._record_failure("board.list.failed", [], error)
                raise

            self._record("board.list.succeeded", records)
            return records

    def get_board(self, board_id: str) -> BoardRecord:
        """查询当前用户的单个 Board，不可见记录按不存在处理。"""

        source_model = {"board_id": board_id}
        with trace_scope():
            self._record("board.get.started", source_model)
            try:
                with self._unit_of_work_factory() as unit_of_work:
                    record = unit_of_work.boards.get(
                        board_id,
                        self._current_user.user_id,
                    )
                if record is None:
                    raise BoardNotFoundError("Board 不存在")
            except Exception as error:
                self._record_failure("board.get.failed", source_model, error)
                raise

            self._record("board.get.succeeded", record)
            return record

    def rename_board(self, board_id: str, board_name: str) -> BoardRecord:
        """只修改 Board 名称并返回更新后的聚合。"""

        source_model = {"board_id": board_id, "board_name": board_name}
        with trace_scope():
            self._record("board.rename.started", source_model)
            try:
                normalized_name = _normalize_board_name(board_name)
                timestamp = _format_timestamp(self._clock())
                with self._mutation_unit_of_work_factory() as unit_of_work:
                    record = unit_of_work.boards.update_name(
                        board_id,
                        self._current_user.user_id,
                        normalized_name,
                        timestamp,
                    )
                    if record is None:
                        raise BoardNotFoundError("Board 不存在")
                    unit_of_work.commit()
            except Exception as error:
                self._record_failure("board.rename.failed", source_model, error)
                raise

            self._record("board.rename.succeeded", record)
            return record

    def delete_board(self, board_id: str) -> None:
        """删除空 Board；存在额外目录时拒绝并整体回滚。"""

        source_model = {"board_id": board_id}
        with trace_scope():
            self._record("board.delete.started", source_model)
            try:
                with self._mutation_unit_of_work_factory() as unit_of_work:
                    record = unit_of_work.boards.get(
                        board_id,
                        self._current_user.user_id,
                    )
                    if record is None:
                        raise BoardNotFoundError("Board 不存在")

                    if (
                        unit_of_work.boards.has_non_root_directories(board_id)
                        or unit_of_work.items.list_active(
                            board_id,
                            self._current_user.user_id,
                        )
                    ):
                        raise BoardNotEmptyError("Board 不是空的，不能删除")
                    if not unit_of_work.boards.delete(
                        board_id,
                        self._current_user.user_id,
                    ):
                        raise BoardNotFoundError("Board 不存在")
                    unit_of_work.commit()
            except Exception as error:
                self._record_failure("board.delete.failed", source_model, error)
                raise

            self._record("board.delete.succeeded", record)

    def _record(
        self,
        event_code: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """通过 fail-open 端口记录当前用户的业务事件。"""

        safe_record_event(
            self._event_logger,
            event_code,
            self._current_user.user_id,
            domain_model,
            error_code,
        )

    def _record_failure(
        self,
        event_code: str,
        domain_model: object,
        error: Exception,
    ) -> None:
        """把领域异常或未知异常转换为稳定日志错误码。"""

        error_code = (
            error.error_code if isinstance(error, BoardError) else "INTERNAL_ERROR"
        )
        self._record(event_code, domain_model, error_code)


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
