"""Directory 领域异常的 HTTP 映射。"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from underrevision.api.errors import error_response, record_request_error
from underrevision.board.directory.errors import (
    DirectoryCycleError,
    DirectoryDepthExceededError,
    DirectoryNameConflictError,
    DirectoryNotFoundError,
    InvalidDirectoryRequestError,
)


def register_directory_error_handlers(app: FastAPI) -> None:
    """注册 Directory 模块的稳定错误合同。"""

    app.add_exception_handler(DirectoryNotFoundError, _not_found_handler)
    app.add_exception_handler(InvalidDirectoryRequestError, _invalid_handler)
    app.add_exception_handler(DirectoryNameConflictError, _name_conflict_handler)
    app.add_exception_handler(DirectoryCycleError, _cycle_handler)
    app.add_exception_handler(DirectoryDepthExceededError, _depth_handler)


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
    """把不可见或不存在的目录映射为 404。"""

    del error
    return _response(
        request,
        status.HTTP_404_NOT_FOUND,
        "DIRECTORY_NOT_FOUND",
        "目录不存在",
    )


async def _invalid_handler(request: Request, error: Exception) -> JSONResponse:
    """把目录领域参数校验失败映射为 422。"""

    return _response(
        request,
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_DIRECTORY_REQUEST",
        str(error),
    )


async def _name_conflict_handler(
    request: Request,
    error: Exception,
) -> JSONResponse:
    """把同级目录名称冲突映射为 409。"""

    del error
    return _response(
        request,
        status.HTTP_409_CONFLICT,
        "DIRECTORY_NAME_CONFLICT",
        "同级目录名称不能重复",
    )


async def _cycle_handler(request: Request, error: Exception) -> JSONResponse:
    """把非法循环移动映射为 409。"""

    del error
    return _response(
        request,
        status.HTTP_409_CONFLICT,
        "DIRECTORY_CYCLE",
        "目录不能移动到自身或子孙目录",
    )


async def _depth_handler(request: Request, error: Exception) -> JSONResponse:
    """把超过目录深度上限映射为 409。"""

    del error
    return _response(
        request,
        status.HTTP_409_CONFLICT,
        "DIRECTORY_DEPTH_EXCEEDED",
        "目录层级超过最大深度",
    )
