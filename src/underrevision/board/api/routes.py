"""Board CRUD HTTP 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from underrevision.board.api.schemas import (
    BoardListResponse,
    BoardNameRequest,
    BoardResponse,
)
from underrevision.board.service import BoardService


router = APIRouter(prefix="/api/v1/boards", tags=["boards"])


def get_board_service(request: Request) -> BoardService:
    """从应用装配状态中取得 Board service。"""

    return request.app.state.board_service


@router.post("", response_model=BoardResponse, status_code=status.HTTP_201_CREATED)
def create_board(
    payload: BoardNameRequest,
    service: BoardService = Depends(get_board_service),
) -> BoardResponse:
    """创建 Board 与根目录。"""

    return BoardResponse.from_record(service.create_board(payload.board_name))


@router.get("", response_model=BoardListResponse)
def list_boards(
    service: BoardService = Depends(get_board_service),
) -> BoardListResponse:
    """返回当前 MVP 用户创建的全部 Board。"""

    items = [BoardResponse.from_record(record) for record in service.list_boards()]
    return BoardListResponse(items=items, total=len(items))


@router.get("/{board_id}", response_model=BoardResponse)
def get_board(
    board_id: str,
    service: BoardService = Depends(get_board_service),
) -> BoardResponse:
    """按 ID 返回单个 Board。"""

    return BoardResponse.from_record(service.get_board(board_id))


@router.patch("/{board_id}", response_model=BoardResponse)
def rename_board(
    board_id: str,
    payload: BoardNameRequest,
    service: BoardService = Depends(get_board_service),
) -> BoardResponse:
    """只修改指定 Board 的名称。"""

    return BoardResponse.from_record(
        service.rename_board(board_id, payload.board_name)
    )


@router.delete("/{board_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_board(
    board_id: str,
    service: BoardService = Depends(get_board_service),
) -> Response:
    """删除空 Board 并返回无正文响应。"""

    service.delete_board(board_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
