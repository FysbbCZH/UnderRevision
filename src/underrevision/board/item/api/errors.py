"""Item 领域异常的 HTTP 映射。"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from underrevision.api.errors import error_response, record_request_error
from underrevision.board.item.errors import (
    InvalidItemRequestError,
    ItemNotFoundError,
    ItemRevisionConflictError,
)


def register_item_error_handlers(app: FastAPI) -> None:
    """注册 Item 模块的稳定错误合同。"""

    app.add_exception_handler(ItemNotFoundError, _not_found_handler)
    app.add_exception_handler(ItemRevisionConflictError, _revision_handler)
    app.add_exception_handler(InvalidItemRequestError, _invalid_handler)


def _response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
) -> JSONResponse:
    """记录请求失败并构造统一错误信封。"""

    record_request_error(request, code)
    return error_response(status_code, code, message)


async def _not_found_handler(request: Request, error: Exception) -> JSONResponse:
    """把不存在、已删除或跨 Board Item 映射为 404。"""

    del error
    return _response(
        request,
        status.HTTP_404_NOT_FOUND,
        "ITEM_NOT_FOUND",
        "Item 不存在",
    )


async def _revision_handler(request: Request, error: Exception) -> JSONResponse:
    """把乐观锁令牌失配映射为 409。"""

    del error
    return _response(
        request,
        status.HTTP_409_CONFLICT,
        "ITEM_REVISION_CONFLICT",
        "Item 已被其他操作修改",
    )


async def _invalid_handler(request: Request, error: Exception) -> JSONResponse:
    """把 Item 名称、分类或修改字段错误映射为 422。"""

    return _response(
        request,
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_ITEM_FILE_REQUEST",
        str(error),
    )
