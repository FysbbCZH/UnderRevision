"""基于 ContextVar 的进程内 trace 生命周期。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4


_TRACE_ID: ContextVar[str | None] = ContextVar("underrevision_trace_id", default=None)


def current_trace_id() -> str | None:
    """返回当前执行上下文的 trace ID；无活动链路时返回 None。"""

    return _TRACE_ID.get()


@contextmanager
def trace_scope(trace_id: str | None = None) -> Iterator[str]:
    """复用现有 trace，或创建一个在退出时自动恢复的新 trace。"""

    active_trace_id = _TRACE_ID.get()
    if active_trace_id is not None:
        yield active_trace_id
        return

    token = _TRACE_ID.set(trace_id or str(uuid4()))
    try:
        yield _TRACE_ID.get() or ""
    finally:
        _TRACE_ID.reset(token)
