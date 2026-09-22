"""HTTP 请求的 trace 生命周期与边界事件。"""

from fastapi import FastAPI, Request

from underrevision.observability.context import trace_scope
from underrevision.observability.ports import safe_record_event


def register_trace_middleware(app: FastAPI) -> None:
    """为每个请求创建独立 trace，并记录进入与响应完成事件。"""

    @app.middleware("http")
    async def trace_request(request: Request, call_next):  # type: ignore[no-untyped-def]
        """在异步请求结束后可靠恢复 ContextVar。"""

        with trace_scope() as trace_id:
            request.state.trace_id = trace_id
            user_id = request.app.state.current_user.user_id
            event_logger = request.app.state.event_logger
            request_model = {
                "method": request.method,
                "path": request.url.path,
            }
            safe_record_event(
                event_logger,
                "http.request.received",
                user_id,
                request_model,
            )
            try:
                response = await call_next(request)
            except Exception:
                safe_record_event(
                    event_logger,
                    "http.request.failed",
                    user_id,
                    request_model,
                    "INTERNAL_ERROR",
                )
                raise

            safe_record_event(
                event_logger,
                "http.response.completed",
                user_id,
                {**request_model, "status_code": response.status_code},
            )
            return response
