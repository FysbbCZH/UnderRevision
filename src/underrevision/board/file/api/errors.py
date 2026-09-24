"""文件与 Snip 领域异常的 HTTP 映射。"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from underrevision.api.errors import error_response, record_request_error
from underrevision.board.file.errors import (
    FileIntegrityMismatchError,
    FileObjectUnavailableError,
    InvalidItemFileRequestError,
    SnipNotActiveError,
    SnipNotFoundError,
)


def register_file_error_handlers(app: FastAPI) -> None:
    """注册文件模块的稳定错误合同。"""

    app.add_exception_handler(SnipNotFoundError, _not_found_handler)
    app.add_exception_handler(SnipNotActiveError, _not_active_handler)
    app.add_exception_handler(FileIntegrityMismatchError, _integrity_handler)
    app.add_exception_handler(InvalidItemFileRequestError, _invalid_handler)
    app.add_exception_handler(FileObjectUnavailableError, _unavailable_handler)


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
    """把不可见、已删除或不存在的 Snip 映射为 404。"""

    del error
    return _response(
        request,
        status.HTTP_404_NOT_FOUND,
        "SNIP_NOT_FOUND",
        "Snip 不存在",
    )


async def _not_active_handler(request: Request, error: Exception) -> JSONResponse:
    """把尚不可用于当前操作的 Snip 映射为 409。"""

    return _response(
        request,
        status.HTTP_409_CONFLICT,
        "SNIP_NOT_ACTIVE",
        str(error),
    )


async def _integrity_handler(request: Request, error: Exception) -> JSONResponse:
    """把内容大小、指纹或编码错误映射为 422。"""

    return _response(
        request,
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "FILE_INTEGRITY_MISMATCH",
        str(error),
    )


async def _invalid_handler(request: Request, error: Exception) -> JSONResponse:
    """把文件请求元数据错误映射为 422。"""

    return _response(
        request,
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_ITEM_FILE_REQUEST",
        str(error),
    )


async def _unavailable_handler(request: Request, error: Exception) -> JSONResponse:
    """把丢失或损坏的本地对象映射为 409。"""

    del error
    return _response(
        request,
        status.HTTP_409_CONFLICT,
        "FILE_OBJECT_UNAVAILABLE",
        "文件对象不可用",
    )
