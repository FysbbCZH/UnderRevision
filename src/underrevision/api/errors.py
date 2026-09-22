"""HTTP API 的统一异常映射。"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from underrevision.board.errors import (
    BoardNotEmptyError,
    BoardNotFoundError,
    InvalidBoardNameError,
)


LOGGER = logging.getLogger(__name__)


def register_error_handlers(app: FastAPI) -> None:
    """注册领域、请求校验和未知异常处理器。"""

    app.add_exception_handler(BoardNotFoundError, _board_not_found_handler)
    app.add_exception_handler(BoardNotEmptyError, _board_not_empty_handler)
    app.add_exception_handler(InvalidBoardNameError, _invalid_board_name_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _internal_error_handler)


async def _board_not_found_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将不可见或不存在的 Board 映射为 404。"""

    del request, error
    return _error_response(
        status.HTTP_404_NOT_FOUND,
        "BOARD_NOT_FOUND",
        "Board 不存在",
    )


async def _board_not_empty_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将非空删除保护映射为 409。"""

    del request, error
    return _error_response(
        status.HTTP_409_CONFLICT,
        "BOARD_NOT_EMPTY",
        "Board 不是空的，不能删除",
    )


async def _invalid_board_name_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将 Board 名称领域校验失败映射为 422。"""

    del request
    return _error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_BOARD_NAME",
        str(error),
    )


async def _validation_error_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将请求结构错误映射为不泄漏内部细节的 422。"""

    del request, error
    return _error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_REQUEST",
        "请求参数不符合要求",
    )


async def _internal_error_handler(request: Request, error: Exception) -> JSONResponse:
    """记录未知异常并向调用方返回稳定的通用错误。"""

    del request
    LOGGER.exception("处理请求时发生未预期异常", exc_info=error)
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "INTERNAL_ERROR",
        "服务暂时不可用",
    )


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    """构造统一 JSON 错误信封。"""

    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )

