"""Board HTTP 请求与响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from underrevision.board.models import BoardRecord


class BoardNameRequest(BaseModel):
    """创建或改名请求，只允许提供 Board 名称。"""

    model_config = ConfigDict(extra="forbid")

    board_name: str


class BoardResponse(BaseModel):
    """对外返回的 Board 与根目录信息。"""

    board_id: str
    board_name: str
    creator_id: str
    root_directory_id: str

    @classmethod
    def from_record(cls, record: BoardRecord) -> BoardResponse:
        """将领域查询结果映射为 API 响应。"""

        return cls(
            board_id=record.board.board_id,
            board_name=record.board.board_name,
            creator_id=record.board.creator_id,
            root_directory_id=record.root_directory_id,
        )


class BoardListResponse(BaseModel):
    """全部 Board 的稳定列表信封。"""

    items: list[BoardResponse]
    total: int = Field(ge=0)


class ErrorDetail(BaseModel):
    """稳定的业务错误详情。"""

    code: str
    message: str


class ErrorResponse(BaseModel):
    """统一错误信封。"""

    error: ErrorDetail

