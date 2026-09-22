"""HTTP API 测试夹具。"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from underrevision.app import create_app
from underrevision.config import AppConfig
from underrevision.observability.context import current_trace_id


class MemoryEventLogger:
    """保存原始事件值的内存日志实现。"""

    def __init__(self) -> None:
        """初始化空事件列表。"""

        self.events: list[dict[str, object]] = []

    def record(
        self,
        event_code: str,
        user_id: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """记录当前 trace 与调用方提供的事件字段。"""

        event: dict[str, object] = {
            "trace_id": current_trace_id(),
            "user_id": user_id,
            "event_code": event_code,
            "domain_model": domain_model,
        }
        if error_code is not None:
            event["error_code"] = error_code
        self.events.append(event)


@pytest.fixture
def event_logger() -> MemoryEventLogger:
    """提供可供断言的内存事件 logger。"""

    return MemoryEventLogger()


@pytest.fixture
def app(tmp_path: Path, event_logger: MemoryEventLogger) -> FastAPI:
    """创建使用独立临时数据库的应用。"""

    data_root = tmp_path / "data"
    config = AppConfig(
        running_mode="local",
        data_root=data_root,
        database_provider="sqlite",
        database_path=data_root / "test.db",
    )
    return create_app(config, event_logger=event_logger)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """创建默认会抛出服务端异常的 API 测试客户端。"""

    return TestClient(app)
