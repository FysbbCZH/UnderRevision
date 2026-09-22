"""Board Directory CRUD HTTP 路由。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status

from underrevision.board.directory.api.schemas import (
    DirectoryCreateRequest,
    DirectoryResponse,
    DirectoryTreeNodeResponse,
    DirectoryTreeResponse,
    DirectoryUpdateRequest,
)
from underrevision.board.directory.service import DirectoryService


router = APIRouter(
    prefix="/api/v1/boards/{board_id}/directories",
    tags=["directories"],
)


def get_directory_service(request: Request) -> DirectoryService:
    """从应用装配状态中取得 Directory service。"""

    return request.app.state.directory_service


@router.post("", response_model=DirectoryResponse, status_code=status.HTTP_201_CREATED)
def create_directory(
    board_id: str,
    payload: DirectoryCreateRequest,
    service: DirectoryService = Depends(get_directory_service),
) -> DirectoryResponse:
    """在 Board 顶层或指定父目录下创建目录。"""

    directory = service.create_directory(
        board_id,
        payload.dir_name,
        payload.parent_id,
    )
    return DirectoryResponse.from_view(directory)


@router.get("", response_model=DirectoryTreeResponse)
def list_directory_tree(
    board_id: str,
    service: DirectoryService = Depends(get_directory_service),
) -> DirectoryTreeResponse:
    """返回隐藏内部根目录后的完整目录树。"""

    nodes = service.list_directory_tree(board_id)
    return DirectoryTreeResponse(
        directories=[DirectoryTreeNodeResponse.from_node(node) for node in nodes]
    )


@router.get("/{dir_id}", response_model=DirectoryResponse)
def get_directory(
    board_id: str,
    dir_id: str,
    service: DirectoryService = Depends(get_directory_service),
) -> DirectoryResponse:
    """返回指定的非根目录。"""

    return DirectoryResponse.from_view(service.get_directory(board_id, dir_id))


@router.patch("/{dir_id}", response_model=DirectoryResponse)
def update_directory(
    board_id: str,
    dir_id: str,
    payload: DirectoryUpdateRequest,
    service: DirectoryService = Depends(get_directory_service),
) -> DirectoryResponse:
    """原子地修改目录名称和/或父目录。"""

    has_name = "dir_name" in payload.model_fields_set
    has_parent = "parent_id" in payload.model_fields_set
    if has_name and has_parent:
        directory = service.update_directory(
            board_id,
            dir_id,
            dir_name=payload.dir_name,
            parent_id=payload.parent_id,
        )
    elif has_name:
        directory = service.update_directory(
            board_id,
            dir_id,
            dir_name=payload.dir_name,
        )
    elif has_parent:
        directory = service.update_directory(
            board_id,
            dir_id,
            parent_id=payload.parent_id,
        )
    else:
        # 空 PATCH 交给领域服务校验，以保持稳定的 Directory 错误合同。
        directory = service.update_directory(board_id, dir_id)
    return DirectoryResponse.from_view(directory)


@router.delete("/{dir_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_directory(
    board_id: str,
    dir_id: str,
    service: DirectoryService = Depends(get_directory_service),
) -> Response:
    """递归删除指定目录及其全部子目录。"""

    service.delete_directory(board_id, dir_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
