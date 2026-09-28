"""本地文件 Item CRUD、下载与组合目录树 HTTP 路由。"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse

from underrevision.board.file.format import content_type_for_file_name
from underrevision.board.file.service import FileService
from underrevision.board.item.api.schemas import (
    ItemDirectoryTreeResponse,
    ItemResponse,
    ItemUpdateRequest,
)
from underrevision.board.item.errors import InvalidItemRequestError
from underrevision.board.item.query_service import ItemQueryService
from underrevision.board.item.service import ItemService


router = APIRouter(prefix="/api/v1/boards/{board_id}/items", tags=["items"])


def get_item_service(request: Request) -> ItemService:
    """从应用状态取得 Item 命令服务。"""

    return request.app.state.item_service


def get_item_query_service(request: Request) -> ItemQueryService:
    """从应用状态取得 Item 组合查询服务。"""

    return request.app.state.item_query_service


def get_file_service(request: Request) -> FileService:
    """从应用状态取得仅由 Item 用例调用的文件服务。"""

    return request.app.state.file_service


@router.post(
    "/files",
    response_model=ItemResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_file_item(
    board_id: str,
    response: Response,
    file: Annotated[UploadFile, File()],
    item_name: Annotated[str, Form()],
    finger_print: Annotated[str, Form()],
    size: Annotated[int, Form()],
    directory_id: Annotated[str | None, Form()] = None,
    categories: Annotated[list[str] | None, Form()] = None,
    service: ItemService = Depends(get_item_service),
) -> ItemResponse:
    """通过文件类型入口上传本地文件并创建可用 Item。"""

    try:
        item = await service.create_file_item(
            board_id,
            item_name,
            file.filename or "",
            finger_print,
            size,
            _upload_chunks(file),
            directory_id,
            categories,
        )
    finally:
        await file.close()
    response.headers["ETag"] = _etag(item.revision)
    return ItemResponse.from_view(item)


@router.get("/tree", response_model=ItemDirectoryTreeResponse)
def get_item_tree(
    board_id: str,
    service: ItemQueryService = Depends(get_item_query_service),
) -> ItemDirectoryTreeResponse:
    """返回根级 Item 和带直属 Item 的活动目录树。"""

    return ItemDirectoryTreeResponse.from_tree(service.get_tree(board_id))


@router.get("/{item_id}", response_model=ItemResponse)
def get_item(
    board_id: str,
    item_id: str,
    response: Response,
    service: ItemService = Depends(get_item_service),
) -> ItemResponse:
    """返回一个 ACTIVE Item。"""

    item = service.get_item(board_id, item_id)
    response.headers["ETag"] = _etag(item.revision)
    return ItemResponse.from_view(item)


@router.get("/{item_id}/content")
def download_item_content(
    board_id: str,
    item_id: str,
    service: FileService = Depends(get_file_service),
) -> StreamingResponse:
    """通过 ACTIVE Item 流式下载其文件内容。"""

    snip, chunks = service.download_item(board_id, item_id)
    encoded_name = quote(snip.name, safe="")
    return StreamingResponse(
        chunks,
        media_type=content_type_for_file_name(snip.name),
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}",
            "Content-Length": str(snip.size),
        },
    )


@router.patch("/{item_id}", response_model=ItemResponse)
def update_item(
    board_id: str,
    item_id: str,
    payload: ItemUpdateRequest,
    response: Response,
    if_match: str = Header(alias="If-Match"),
    service: ItemService = Depends(get_item_service),
) -> ItemResponse:
    """使用 If-Match 乐观锁修改 Item 元数据。"""

    kwargs: dict[str, object] = {}
    if "item_name" in payload.model_fields_set:
        kwargs["item_name"] = payload.item_name
    if "directory_id" in payload.model_fields_set:
        kwargs["directory_id"] = payload.directory_id
    if "categories" in payload.model_fields_set:
        kwargs["categories"] = payload.categories
    item = service.update_item(
        board_id,
        item_id,
        _parse_if_match(if_match),
        **kwargs,
    )
    response.headers["ETag"] = _etag(item.revision)
    return ItemResponse.from_view(item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    board_id: str,
    item_id: str,
    if_match: str = Header(alias="If-Match"),
    service: ItemService = Depends(get_item_service),
) -> Response:
    """使用 If-Match 将 ACTIVE Item 标记为 DELETE。"""

    service.delete_item(board_id, item_id, _parse_if_match(if_match))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _etag(revision: str) -> str:
    """生成强 ETag。"""

    return f'"{revision}"'


async def _upload_chunks(file: UploadFile) -> AsyncIterator[bytes]:
    """从框架临时文件分块读取，避免在应用层一次性加载全部内容。"""

    while chunk := await file.read(64 * 1024):
        yield chunk


def _parse_if_match(value: str) -> str:
    """解析单个强 If-Match 值，不接受通配符或多值条件。"""

    normalized = value.strip()
    if (
        not normalized
        or normalized == "*"
        or "," in normalized
        or normalized.startswith("W/")
    ):
        raise InvalidItemRequestError("If-Match 必须包含单个强 revision")
    if normalized.startswith('"') and normalized.endswith('"'):
        normalized = normalized[1:-1]
    if not normalized or '"' in normalized:
        raise InvalidItemRequestError("If-Match revision 不合法")
    return normalized
