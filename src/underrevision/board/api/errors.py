"""Board 领域异常的 HTTP 映射。"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from underrevision.api.errors import error_response, record_request_error
from underrevision.board.errors import (
    BoardNotEmptyError,
    BoardNotFoundError,
    InvalidBoardNameError,
)


def register_board_error_handlers(app: FastAPI) -> None:
    """注册仅属于 Board 模块的领域异常处理器。"""

    app.add_exception_handler(BoardNotFoundError, _board_not_found_handler)
    app.add_exception_handler(BoardNotEmptyError, _board_not_empty_handler)
    app.add_exception_handler(InvalidBoardNameError, _invalid_board_name_handler)


async def _board_not_found_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将不可见或不存在的 Board 映射为 404。"""

    del error
    record_request_error(request, "BOARD_NOT_FOUND")
    return error_response(
        status.HTTP_404_NOT_FOUND,
        "BOARD_NOT_FOUND",
        "Board 不存在",
    )


async def _board_not_empty_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将非空删除保护映射为 409。"""

    del error
    record_request_error(request, "BOARD_NOT_EMPTY")
    return error_response(
        status.HTTP_409_CONFLICT,
        "BOARD_NOT_EMPTY",
        "Board 不是空的，不能删除",
    )


async def _invalid_board_name_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将 Board 名称领域校验失败映射为 422。"""

    record_request_error(request, "INVALID_BOARD_NAME")
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_BOARD_NAME",
        str(error),
    )
