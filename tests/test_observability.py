"""trace 上下文与 JSON 事件日志测试。"""

import asyncio
import json
from datetime import datetime, timezone
from io import StringIO

from underrevision.models.board.board import Board, BoardRecord
from underrevision.models.board.snip import (
    Snip,
    SnipSource,
    SnipStatus,
    SnipType,
)
from underrevision.observability.context import current_trace_id, trace_scope
from underrevision.observability.json_logger import JsonEventLogger
from underrevision.observability.ports import safe_record_event


def test_json_event_contains_required_fields_and_real_model() -> None:
    """成功事件应是可解析 JSON，并保留真实领域模型结构。"""

    output = StringIO()
    logger = JsonEventLogger.to_stream(
        output,
        clock=lambda: datetime(
            2026,
            9,
            22,
            4,
            0,
            0,
            123_000,
            tzinfo=timezone.utc,
        ),
    )
    record = BoardRecord(
        board=Board("board-1", "Board", "dev123456"),
        root_directory_id="root-1",
    )

    with trace_scope("trace-1"):
        logger.record("board.get.succeeded", "dev123456", record)

    event = json.loads(output.getvalue())
    assert event == {
        "trace_id": "trace-1",
        "user_id": "dev123456",
        "timestamp": "2026-09-22T12:00:00.123+08:00",
        "event_code": "board.get.succeeded",
        "domain_model": {
            "board": {
                "board_id": "board-1",
                "board_name": "Board",
                "creator_id": "dev123456",
            },
            "root_directory_id": "root-1",
        },
    }


def test_json_event_redacts_sensitive_fields() -> None:
    """认证信息与未来文件正文不得出现在结构化事件中。"""

    output = StringIO()
    logger = JsonEventLogger.to_stream(output)

    with trace_scope("trace-redaction"):
        logger.record(
            "security.sample",
            "dev123456",
            {"token": "secret-token", "file_content": "private", "name": "safe"},
        )

    model = json.loads(output.getvalue())["domain_model"]
    assert model == {
        "token": "[REDACTED]",
        "file_content": "[REDACTED]",
        "name": "safe",
    }


def test_json_event_serializes_snip_datetime() -> None:
    """Snip 清理事件应将更新时间序列化为统一时区的 ISO 8601 字符串。"""

    output = StringIO()
    fallback = StringIO()
    logger = JsonEventLogger.to_stream(output, fallback_stream=fallback)
    snip = Snip(
        snip_id="snip-1",
        type=SnipType.FILE,
        source=SnipSource.LOCAL,
        finger_print="a" * 64,
        name="paper.txt",
        size=4,
        object_key=f"snip/files/{'a' * 64}-paper.txt",
        status=SnipStatus.ACTIVE,
        update_at=datetime(2026, 9, 28, 3, 17, 16, 210_000, tzinfo=timezone.utc),
    )

    with trace_scope("trace-snip-cleanup"):
        logger.record("snip.cleanup.active.revoked", "system", snip)

    event = json.loads(output.getvalue())
    assert event["domain_model"]["update_at"] == "2026-09-28T11:17:16.210+08:00"
    assert fallback.getvalue() == ""


def test_error_event_includes_stable_error_code() -> None:
    """异常事件应比成功事件多出稳定 error_code 字段。"""

    output = StringIO()
    logger = JsonEventLogger.to_stream(output)

    with trace_scope("trace-error"):
        logger.record(
            "board.get.failed",
            "dev123456",
            {"board_id": "missing"},
            "BOARD_NOT_FOUND",
        )

    assert json.loads(output.getvalue())["error_code"] == "BOARD_NOT_FOUND"


def test_serialization_failure_uses_minimal_model_and_stderr_event() -> None:
    """未知模型类型应降级，而不是阻断原始业务事件。"""

    output = StringIO()
    fallback = StringIO()
    logger = JsonEventLogger.to_stream(output, fallback_stream=fallback)

    with trace_scope("trace-fallback"):
        logger.record("board.sample.succeeded", "dev123456", object())

    event = json.loads(output.getvalue())
    fallback_event = json.loads(fallback.getvalue())
    assert event["domain_model"] == {
        "model_type": "object",
        "serialization_error": True,
    }
    assert fallback_event["event_code"] == "event.serialization.failed"
    assert fallback_event["error_code"] == "LOG_SERIALIZATION_ERROR"


def test_safe_record_event_is_fail_open(capsys) -> None:
    """日志端口抛错时业务调用方只收到标准错误兜底。"""

    class BrokenLogger:
        """模拟不遵守 fail-open 约定的第三方 logger。"""

        def record(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
            """始终抛出输出故障。"""

            del args, kwargs
            raise OSError("broken stream")

    safe_record_event(BrokenLogger(), "board.test", "dev123456", {})

    assert "event.logging.failed" in capsys.readouterr().err


def test_concurrent_trace_scopes_do_not_cross() -> None:
    """并发协程切换后仍应读取各自的 trace。"""

    async def worker(trace_id: str) -> tuple[str | None, str | None]:
        """在一次调度切换前后读取同一 trace。"""

        with trace_scope(trace_id):
            before = current_trace_id()
            await asyncio.sleep(0)
            return before, current_trace_id()

    async def run_workers() -> list[tuple[str | None, str | None]]:
        """并发运行两个独立 trace。"""

        return await asyncio.gather(worker("trace-a"), worker("trace-b"))

    assert asyncio.run(run_workers()) == [
        ("trace-a", "trace-a"),
        ("trace-b", "trace-b"),
    ]
    assert current_trace_id() is None
