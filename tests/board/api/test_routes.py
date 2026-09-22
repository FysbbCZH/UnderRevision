"""Board CRUD HTTP API 集成测试。"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from underrevision.observability.context import current_trace_id


def test_board_crud_flow(client: TestClient) -> None:
    """五个 Board 端点应形成完整 CRUD 闭环。"""

    empty = client.get("/api/v1/boards")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0}

    created = client.post("/api/v1/boards", json={"board_name": "  Project  "})
    assert created.status_code == 201
    created_body = created.json()
    assert created_body["board_name"] == "Project"
    assert created_body["creator_id"] == "dev123456"
    assert "root_directory_id" not in created_body
    board_id = created_body["board_id"]

    listed = client.get("/api/v1/boards")
    assert listed.status_code == 200
    assert listed.json() == {"items": [created_body], "total": 1}

    loaded = client.get(f"/api/v1/boards/{board_id}")
    assert loaded.status_code == 200
    assert loaded.json() == created_body

    renamed = client.patch(
        f"/api/v1/boards/{board_id}",
        json={"board_name": "Renamed"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["board_name"] == "Renamed"

    deleted = client.delete(f"/api/v1/boards/{board_id}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert client.get(f"/api/v1/boards/{board_id}").status_code == 404


def test_duplicate_board_names_are_allowed(client: TestClient) -> None:
    """API 不应擅自要求 Board 名称唯一。"""

    first = client.post("/api/v1/boards", json={"board_name": "Same"})
    second = client.post("/api/v1/boards", json={"board_name": "Same"})

    assert first.status_code == second.status_code == 201
    assert first.json()["board_id"] != second.json()["board_id"]


def test_validation_and_not_found_errors_use_stable_envelope(
    client: TestClient,
    event_logger,
) -> None:
    """422 和 404 必须返回统一错误信封。"""

    invalid_name = client.post("/api/v1/boards", json={"board_name": "   "})
    invalid_body = client.post(
        "/api/v1/boards",
        json={"board_name": "Valid", "unexpected": True},
    )
    missing = client.get("/api/v1/boards/missing")

    assert invalid_name.status_code == 422
    assert invalid_name.json()["error"]["code"] == "INVALID_BOARD_NAME"
    assert invalid_body.status_code == 422
    assert invalid_body.json() == {
        "error": {
            "code": "INVALID_REQUEST",
            "message": "请求参数不符合要求",
        }
    }
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "BOARD_NOT_FOUND"
    error_codes = {
        event["error_code"]
        for event in event_logger.events
        if event["event_code"] == "http.request.failed"
    }
    assert {"INVALID_BOARD_NAME", "INVALID_REQUEST", "BOARD_NOT_FOUND"} <= error_codes


def test_non_empty_board_returns_conflict(
    app: FastAPI,
    client: TestClient,
    event_logger,
) -> None:
    """存在额外目录的 Board 删除时应返回 409 并保留数据。"""

    created = client.post("/api/v1/boards", json={"board_name": "Protected"}).json()
    connection = app.state.database.connect()
    try:
        root = connection.execute(
            """
            SELECT directory_id
            FROM directories
            WHERE board_id = ? AND parent_directory_id IS NULL
            """,
            (created["board_id"],),
        ).fetchone()
        assert root is not None
        connection.execute("BEGIN")
        connection.execute(
            """
            INSERT INTO directories (
                directory_id, board_id, parent_directory_id,
                directory_name, creator_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "child-directory",
                created["board_id"],
                root["directory_id"],
                "Child",
                created["creator_id"],
                "2026-09-22T04:00:00+00:00",
            ),
        )
        connection.commit()
    finally:
        connection.close()

    response = client.delete(f"/api/v1/boards/{created['board_id']}")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BOARD_NOT_EMPTY"
    assert client.get(f"/api/v1/boards/{created['board_id']}").status_code == 200
    assert any(
        event.get("error_code") == "BOARD_NOT_EMPTY"
        for event in event_logger.events
    )


def test_unknown_error_does_not_leak_details(app: FastAPI, event_logger) -> None:
    """未知异常只返回稳定 500，不暴露内部文本。"""

    class BrokenService:
        """测试未知异常映射的故障服务。"""

        def list_boards(self) -> list[object]:
            """模拟持久化层抛出敏感异常。"""

            raise RuntimeError("secret database path")

    app.state.board_service = BrokenService()
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/api/v1/boards")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "服务暂时不可用"}
    }
    assert "secret" not in response.text
    assert any(
        event.get("error_code") == "INTERNAL_ERROR"
        for event in event_logger.events
    )


def test_data_persists_across_app_recreation(app: FastAPI) -> None:
    """应用重新装配后应继续读取同一 SQLite 文件的数据。"""

    first_client = TestClient(app)
    created = first_client.post(
        "/api/v1/boards",
        json={"board_name": "Persistent"},
    ).json()

    from underrevision.app import create_app

    recreated = create_app(app.state.config)
    second_client = TestClient(recreated)

    response = second_client.get(f"/api/v1/boards/{created['board_id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_create_request_records_one_trace_across_all_layers(
    client: TestClient,
    event_logger,
) -> None:
    """一次创建请求的 HTTP、service 与 persistence 事件应共享 trace。"""

    response = client.post("/api/v1/boards", json={"board_name": "Logged"})

    assert response.status_code == 201
    events = event_logger.events
    assert [event["event_code"] for event in events] == [
        "http.request.received",
        "board.create.started",
        "board.persistence.add.succeeded",
        "board.create.succeeded",
        "http.response.completed",
    ]
    trace_ids = {event["trace_id"] for event in events}
    assert len(trace_ids) == 1
    assert next(iter(trace_ids))
    assert all(event["user_id"] == "dev123456" for event in events)
    assert current_trace_id() is None


def test_adjacent_requests_use_different_traces(
    client: TestClient,
    event_logger,
) -> None:
    """相邻请求不得沿用上一次请求的 trace。"""

    assert client.get("/api/v1/boards").status_code == 200
    assert client.get("/api/v1/boards").status_code == 200

    received = [
        event
        for event in event_logger.events
        if event["event_code"] == "http.request.received"
    ]
    assert len(received) == 2
    assert received[0]["trace_id"] != received[1]["trace_id"]


def test_validation_failure_records_stable_error_code(
    client: TestClient,
    event_logger,
) -> None:
    """请求结构错误应记录稳定错误码且不改变原有响应。"""

    response = client.post(
        "/api/v1/boards",
        json={"board_name": "Valid", "unexpected": True},
    )

    assert response.status_code == 422
    failed = [
        event
        for event in event_logger.events
        if event["event_code"] == "http.request.failed"
    ]
    assert failed[-1]["error_code"] == "INVALID_REQUEST"


def test_empty_list_success_event_uses_empty_array(
    client: TestClient,
    event_logger,
) -> None:
    """空查询结果应保持数组类型，而不是日志显示文本。"""

    response = client.get("/api/v1/boards")

    assert response.json() == {"items": [], "total": 0}
    succeeded = [
        event
        for event in event_logger.events
        if event["event_code"] == "board.list.succeeded"
    ]
    assert succeeded[-1]["domain_model"] == []
