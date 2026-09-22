"""HTTP API 测试夹具。"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from underrevision.app import create_app
from underrevision.config import AppConfig


@pytest.fixture
def app(tmp_path: Path) -> FastAPI:
    """创建使用独立临时数据库的应用。"""

    data_root = tmp_path / "data"
    config = AppConfig(
        running_mode="local",
        data_root=data_root,
        database_provider="sqlite",
        database_path=data_root / "test.db",
    )
    return create_app(config)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    """创建默认会抛出服务端异常的 API 测试客户端。"""

    return TestClient(app)

