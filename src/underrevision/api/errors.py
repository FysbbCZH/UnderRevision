"""HTTP API 的统一异常映射。"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from underrevision.observability.ports import safe_record_event

LOGGER = logging.getLogger(__name__)


def register_common_error_handlers(app: FastAPI) -> None:
    """注册请求校验与未知异常等应用级处理器。"""

    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _internal_error_handler)


async def _validation_error_handler(
    request: Request, error: Exception
) -> JSONResponse:
    """将请求结构错误映射为不泄漏内部细节的 422。"""

    del error
    record_request_error(request, "INVALID_REQUEST")
    return error_response(
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "INVALID_REQUEST",
        "请求参数不符合要求",
    )


async def _internal_error_handler(request: Request, error: Exception) -> JSONResponse:
    """记录未知异常并向调用方返回稳定的通用错误。"""

    LOGGER.exception("处理请求时发生未预期异常", exc_info=error)
    record_request_error(request, "INTERNAL_ERROR")
    return error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "INTERNAL_ERROR",
        "服务暂时不可用",
    )


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    """构造统一 JSON 错误信封。"""

    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def record_request_error(request: Request, error_code: str) -> None:
    """记录不含异常详情的稳定 HTTP 失败事件。"""

    safe_record_event(
        request.app.state.event_logger,
        "http.request.failed",
        request.app.state.current_user.user_id,
        {"method": request.method, "path": request.url.path},
        error_code,
    )
