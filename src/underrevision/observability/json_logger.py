"""标准输出 JSON Lines 事件日志实现。"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import fields, is_dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import TextIO
from uuid import uuid4

from underrevision.observability.context import current_trace_id


BEIJING_TIMEZONE = timezone(timedelta(hours=8))
_REDACTED = "[REDACTED]"
_SENSITIVE_KEYS = {
    "authorization",
    "credential",
    "file_content",
    "password",
    "secret",
    "token",
}


class _RaisingStreamHandler(logging.StreamHandler):
    """把底层输出故障交还给 JsonEventLogger 统一降级。"""

    def handleError(self, record: logging.LogRecord) -> None:
        """重新抛出当前输出异常。"""

        del record
        raise


class JsonEventLogger:
    """将事件序列化为单行 JSON 并通过标准库 logging 输出。"""

    def __init__(
        self,
        logger: logging.Logger,
        clock: Callable[[], datetime] | None = None,
        fallback_stream: TextIO | None = None,
    ) -> None:
        """注入已配置 logger、时钟与故障兜底输出。"""

        self._logger = logger
        self._clock = clock or (lambda: datetime.now(BEIJING_TIMEZONE))
        self._fallback_stream = fallback_stream

    @classmethod
    def to_stream(
        cls,
        stream: TextIO,
        *,
        clock: Callable[[], datetime] | None = None,
        fallback_stream: TextIO | None = None,
    ) -> JsonEventLogger:
        """创建写入指定流的独立 logger，便于应用装配和测试替换。"""

        logger = logging.getLogger(f"underrevision.events.{uuid4()}")
        logger.handlers.clear()
        logger.setLevel(logging.INFO)
        logger.propagate = False
        handler = _RaisingStreamHandler(stream)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        return cls(logger, clock=clock, fallback_stream=fallback_stream)

    @classmethod
    def to_stdout(cls) -> JsonEventLogger:
        """创建生产环境使用的标准输出 JSON Lines logger。"""

        return cls.to_stream(sys.stdout)

    def record(
        self,
        event_code: str,
        user_id: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """序列化并输出事件；所有日志故障均在边界内降级。"""

        timestamp = _format_timestamp(self._clock())
        trace_id = current_trace_id() or str(uuid4())
        try:
            serialized_model = _to_json_value(domain_model)
        except Exception:
            serialized_model = {
                "model_type": type(domain_model).__name__,
                "serialization_error": True,
            }
            self._write_fallback(
                trace_id=trace_id,
                user_id=user_id,
                timestamp=timestamp,
                event_code="event.serialization.failed",
                domain_model=serialized_model,
                error_code="LOG_SERIALIZATION_ERROR",
            )

        event = _build_event(
            trace_id=trace_id,
            user_id=user_id,
            timestamp=timestamp,
            event_code=event_code,
            domain_model=serialized_model,
            error_code=error_code,
        )
        try:
            self._logger.info(json.dumps(event, ensure_ascii=False, separators=(",", ":")))
        except Exception:
            self._write_fallback(
                trace_id=event["trace_id"],
                user_id=user_id,
                timestamp=timestamp,
                event_code="event.logging.failed",
                domain_model={"original_event_code": event_code},
                error_code="LOG_OUTPUT_ERROR",
            )

    def _write_fallback(self, **event_fields: object) -> None:
        """尽最大努力向标准错误写入最小结构化故障事件。"""

        stream = self._fallback_stream or sys.stderr
        try:
            event = _build_event(**event_fields)
            stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")))
            stream.write("\n")
            stream.flush()
        except Exception:
            pass


def _build_event(
    *,
    trace_id: object,
    user_id: object,
    timestamp: object,
    event_code: object,
    domain_model: object,
    error_code: object = None,
) -> dict[str, object]:
    """按固定字段顺序构造事件。"""

    event = {
        "trace_id": trace_id,
        "user_id": user_id,
        "timestamp": timestamp,
        "event_code": event_code,
        "domain_model": domain_model,
    }
    if error_code is not None:
        event["error_code"] = error_code
    return event


def _format_timestamp(value: datetime) -> str:
    """输出固定 UTC+08:00、毫秒精度的 ISO 8601 时间。"""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(BEIJING_TIMEZONE).isoformat(timespec="milliseconds")


def _to_json_value(value: object, field_name: str | None = None) -> object:
    """集中转换领域模型，并按字段名脱敏潜在秘密。"""

    if field_name is not None and _is_sensitive(field_name):
        return _REDACTED
    if isinstance(value, Enum):
        return _to_json_value(value.value, field_name)
    if isinstance(value, datetime):
        return _format_timestamp(value)
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _to_json_value(getattr(value, field.name), field.name)
            for field in fields(value)
        }
    if isinstance(value, Mapping):
        return {
            str(key): _to_json_value(item, str(key))
            for key, item in value.items()
        }
    if isinstance(value, Sequence) and not isinstance(value, str | bytes | bytearray):
        return [_to_json_value(item) for item in value]
    raise TypeError(f"不支持的事件模型类型：{type(value).__name__}")


def _is_sensitive(field_name: str) -> bool:
    """识别认证信息和未来文件正文等不得输出的字段。"""

    normalized = field_name.lower()
    return normalized in _SENSITIVE_KEYS or normalized.endswith("_content")
