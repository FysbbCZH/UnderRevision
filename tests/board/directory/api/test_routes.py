"""Directory CRUD HTTP API 集成测试。"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from underrevision.app import create_app
from underrevision.config import AppConfig
from underrevision.observability.context import current_trace_id


def _create_board(client: TestClient, name: str = "Board") -> str:
    """创建测试 Board 并返回其 ID。"""

    response = client.post("/api/v1/boards", json={"board_name": name})
    assert response.status_code == 201
    return response.json()["board_id"]


def test_directory_crud_tree_and_recursive_delete(client: TestClient) -> None:
    """五个目录端点应形成隐藏根目录的完整管理闭环。"""

    board_id = _create_board(client)
    base_url = f"/api/v1/boards/{board_id}/directories"

    empty = client.get(base_url)
    assert empty.status_code == 200
    assert empty.json() == {"directories": []}

    parent_response = client.post(base_url, json={"dir_name": "  Parent  "})
    assert parent_response.status_code == 201
    parent = parent_response.json()
    assert parent == {
        "dir_id": parent["dir_id"],
        "dir_name": "Parent",
        "parent_id": None,
        "board_id": board_id,
        "creator_id": "dev123456",
    }

    child_response = client.post(
        base_url,
        json={"dir_name": "Child", "parent_id": parent["dir_id"]},
    )
    assert child_response.status_code == 201
    child = child_response.json()
    assert child["parent_id"] == parent["dir_id"]

    loaded = client.get(f"{base_url}/{child['dir_id']}")
    assert loaded.status_code == 200
    assert loaded.json() == child

    tree = client.get(base_url)
    assert tree.status_code == 200
    assert tree.json()["directories"] == [
        {**parent, "children": [{**child, "children": []}]}
    ]

    moved = client.patch(
        f"{base_url}/{child['dir_id']}",
        json={"dir_name": "Renamed", "parent_id": None},
    )
    assert moved.status_code == 200
    assert moved.json()["dir_name"] == "Renamed"
    assert moved.json()["parent_id"] is None

    nested = client.post(
        base_url,
        json={"dir_name": "Nested", "parent_id": parent["dir_id"]},
    ).json()
    deleted = client.delete(f"{base_url}/{parent['dir_id']}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get(f"{base_url}/{nested['dir_id']}").status_code == 404
    assert [item["dir_name"] for item in client.get(base_url).json()["directories"]] == [
        "Renamed"
    ]
    assert client.delete(f"{base_url}/{child['dir_id']}").status_code == 204
    assert client.delete(f"/api/v1/boards/{board_id}").status_code == 204


def test_directory_errors_use_stable_contracts(
    client: TestClient,
    event_logger,
) -> None:
    """领域失败与请求结构失败应映射为稳定状态码和错误码。"""

    board_id = _create_board(client)
    base_url = f"/api/v1/boards/{board_id}/directories"
    parent = client.post(base_url, json={"dir_name": "Parent"}).json()
    child = client.post(
        base_url,
        json={"dir_name": "Child", "parent_id": parent["dir_id"]},
    ).json()

    duplicate = client.post(base_url, json={"dir_name": " Parent "})
    invalid_name = client.post(base_url, json={"dir_name": "   "})
    invalid_body = client.patch(f"{base_url}/{parent['dir_id']}", json={})
    missing = client.get(f"{base_url}/missing")
    cycle = client.patch(
        f"{base_url}/{parent['dir_id']}",
        json={"parent_id": child["dir_id"]},
    )

    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "DIRECTORY_NAME_CONFLICT"
    assert invalid_name.status_code == 422
    assert invalid_name.json()["error"]["code"] == "INVALID_DIRECTORY_REQUEST"
    assert invalid_body.status_code == 422
    assert invalid_body.json()["error"]["code"] == "INVALID_DIRECTORY_REQUEST"
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "DIRECTORY_NOT_FOUND"
    assert cycle.status_code == 409
    assert cycle.json()["error"]["code"] == "DIRECTORY_CYCLE"

    error_codes = {
        event["error_code"]
        for event in event_logger.events
        if event["event_code"] == "http.request.failed"
    }
    assert {
        "DIRECTORY_NAME_CONFLICT",
        "INVALID_DIRECTORY_REQUEST",
        "DIRECTORY_NOT_FOUND",
        "DIRECTORY_CYCLE",
    } <= error_codes


def test_directory_create_records_one_trace_across_layers(
    client: TestClient,
    event_logger,
) -> None:
    """目录创建的 HTTP、service 和 persistence 事件应共享 trace。"""

    board_id = _create_board(client)
    event_logger.events.clear()

    response = client.post(
        f"/api/v1/boards/{board_id}/directories",
        json={"dir_name": "Logged"},
    )

    assert response.status_code == 201
    event_codes = [event["event_code"] for event in event_logger.events]
    assert event_codes[0] == "http.request.received"
    assert event_codes[-1] == "http.response.completed"
    assert "directory.create.started" in event_codes
    assert "directory.persistence.add.succeeded" in event_codes
    assert "directory.create.succeeded" in event_codes
    trace_ids = {event["trace_id"] for event in event_logger.events}
    assert len(trace_ids) == 1
    assert next(iter(trace_ids))
    assert all(event["user_id"] == "dev123456" for event in event_logger.events)
    assert current_trace_id() is None


def test_directory_routes_do_not_expose_internal_root_id(client: TestClient) -> None:
    """单项响应和树响应都不得泄露内部根目录标识。"""

    board_id = _create_board(client)
    base_url = f"/api/v1/boards/{board_id}/directories"
    created = client.post(base_url, json={"dir_name": "Top"}).json()

    assert created["parent_id"] is None
    assert client.get(f"{base_url}/{created['dir_id']}").json()["parent_id"] is None
    tree = client.get(base_url).json()
    assert tree["directories"][0]["parent_id"] is None
    assert "root_directory_id" not in str(tree)


def test_custom_directory_depth_is_enforced_by_api(
    tmp_path: Path,
    event_logger,
) -> None:
    """应用装配的自定义深度应限制目录创建并返回稳定 409。"""

    data_root = tmp_path / "depth-data"
    config = AppConfig(
        running_mode="local",
        data_root=data_root,
        database_provider="sqlite",
        database_path=data_root / "depth.db",
        max_directory_depth=2,
    )
    client = TestClient(create_app(config, event_logger=event_logger))
    board_id = _create_board(client, "Depth")
    base_url = f"/api/v1/boards/{board_id}/directories"
    level_one = client.post(base_url, json={"dir_name": "L1"}).json()
    level_two = client.post(
        base_url,
        json={"dir_name": "L2", "parent_id": level_one["dir_id"]},
    ).json()

    exceeded = client.post(
        base_url,
        json={"dir_name": "L3", "parent_id": level_two["dir_id"]},
    )

    assert exceeded.status_code == 409
    assert exceeded.json()["error"]["code"] == "DIRECTORY_DEPTH_EXCEEDED"


def test_directory_tree_persists_across_app_recreation(app: FastAPI) -> None:
    """应用重新装配后应从同一 SQLite 文件恢复完整目录树。"""

    first_client = TestClient(app)
    board_id = _create_board(first_client, "Persistent Tree")
    base_url = f"/api/v1/boards/{board_id}/directories"
    parent = first_client.post(base_url, json={"dir_name": "Parent"}).json()
    first_client.post(
        base_url,
        json={"dir_name": "Child", "parent_id": parent["dir_id"]},
    )

    recreated = create_app(app.state.config)
    response = TestClient(recreated).get(base_url)

    assert response.status_code == 200
    assert response.json()["directories"][0]["dir_name"] == "Parent"
    assert response.json()["directories"][0]["children"][0]["dir_name"] == "Child"


def test_unknown_directory_error_does_not_leak_details(
    app: FastAPI,
    event_logger,
) -> None:
    """目录端点的未知异常应复用稳定 500 错误合同。"""

    class BrokenDirectoryService:
        """测试未知异常映射的故障服务。"""

        def list_directory_tree(self, board_id: str) -> tuple[object, ...]:
            """模拟目录查询抛出含敏感文本的异常。"""

            del board_id
            raise RuntimeError("secret directory storage path")

    app.state.directory_service = BrokenDirectoryService()
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/api/v1/boards/board-1/directories")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "服务暂时不可用"}
    }
    assert "secret" not in response.text
    assert any(
        event.get("error_code") == "INTERNAL_ERROR"
        for event in event_logger.events
    )
