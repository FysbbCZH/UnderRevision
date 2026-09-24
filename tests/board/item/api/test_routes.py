"""本地文件 Item CRUD 与组合树 API 集成测试。"""

import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient


def _create_file_item(
    client: TestClient,
    board_id: str,
    content: bytes,
    *,
    item_name: str = "Paper",
    file_name: str = "paper.txt",
    directory_id: str | None = None,
    categories: list[str] | None = None,
):
    """通过文件类型 Item 入口上传文件并创建 Item。"""

    data: dict[str, object] = {
        "item_name": item_name,
        "finger_print": hashlib.sha256(content).hexdigest(),
        "size": str(len(content)),
    }
    if directory_id is not None:
        data["directory_id"] = directory_id
    if categories is not None:
        # multipart 无法表达显式空列表；空表单值等价覆盖“提供但为空”。
        data["categories"] = categories or [""]
    return client.post(
        f"/api/v1/boards/{board_id}/items/files",
        data=data,
        files={"file": (file_name, content, "text/plain")},
    )


def _snip_status(app: FastAPI, snip_id: str) -> str:
    """直接读取维护任务后的内部 Snip 状态。"""

    connection = app.state.database.connect()
    try:
        row = connection.execute(
            "SELECT status FROM snips WHERE snip_id = ?",
            (snip_id,),
        ).fetchone()
        assert row is not None
        return str(row["status"])
    finally:
        connection.close()


def test_item_crud_revision_tree_and_download(
    app: FastAPI,
    client: TestClient,
) -> None:
    """一个 multipart 请求应建立可立即查询、修改和下载的 Item。"""

    board_id = client.post(
        "/api/v1/boards", json={"board_name": "Items"}
    ).json()["board_id"]
    directory = client.post(
        f"/api/v1/boards/{board_id}/directories",
        json={"dir_name": "Data"},
    ).json()
    content = "本地文件".encode()

    created = _create_file_item(
        client,
        board_id,
        content,
        item_name="  Paper  ",
    )
    assert created.status_code == 201
    item = created.json()
    snip_id = item["item_source_id"]
    etag = created.headers["etag"]
    assert item["item_name"] == "Paper"
    assert item["directory_id"] is None
    assert item["item_category"] == ["ALL"]
    assert etag == f'"{item["revision"]}"'

    loaded = client.get(f"/api/v1/boards/{board_id}/items/{item['item_id']}")
    assert loaded.status_code == 200
    assert loaded.json() == item
    assert loaded.headers["etag"] == etag

    stale = client.patch(
        f"/api/v1/boards/{board_id}/items/{item['item_id']}",
        json={"item_name": "Stale"},
        headers={"If-Match": '"stale"'},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "ITEM_REVISION_CONFLICT"

    updated = client.patch(
        f"/api/v1/boards/{board_id}/items/{item['item_id']}",
        json={
            "item_name": "Renamed",
            "directory_id": directory["dir_id"],
            "categories": ["REFERENCE", "DATA", "DATA"],
        },
        headers={"If-Match": etag},
    )
    assert updated.status_code == 200
    updated_item = updated.json()
    updated_etag = updated.headers["etag"]
    assert updated_item["directory_id"] == directory["dir_id"]
    assert updated_item["item_category"] == ["DATA", "REFERENCE"]
    assert updated_etag != etag

    tree = client.get(f"/api/v1/boards/{board_id}/items/tree")
    assert tree.status_code == 200
    assert tree.json()["root_items"] == []
    assert tree.json()["directories"][0]["items"] == [updated_item]

    downloaded = client.get(
        f"/api/v1/boards/{board_id}/items/{item['item_id']}/content"
    )
    assert downloaded.status_code == 200
    assert downloaded.content == content

    deleted = client.delete(
        f"/api/v1/boards/{board_id}/items/{item['item_id']}",
        headers={"If-Match": updated_etag},
    )
    assert deleted.status_code == 204
    assert client.get(
        f"/api/v1/boards/{board_id}/items/{item['item_id']}"
    ).status_code == 404
    assert client.get(
        f"/api/v1/boards/{board_id}/items/{item['item_id']}/content"
    ).json()["error"]["code"] == "ITEM_NOT_FOUND"

    # 将清理时间推进到宽限期外，覆盖最后引用删除后的完整清理路径。
    connection = app.state.database.connect()
    try:
        connection.execute("BEGIN")
        connection.execute(
            "UPDATE snips SET update_at = ? WHERE snip_id = ?",
            ("2000-01-01T00:00:00+00:00", snip_id),
        )
        connection.commit()
    finally:
        connection.close()
    app.state.snip_maintenance.run_once()
    assert _snip_status(app, snip_id) == "REVOKE"

    connection = app.state.database.connect()
    try:
        connection.execute("BEGIN")
        connection.execute(
            "UPDATE snips SET update_at = ? WHERE snip_id = ?",
            ("2000-01-01T00:00:00+00:00", snip_id),
        )
        connection.commit()
    finally:
        connection.close()
    app.state.snip_maintenance.run_once()
    assert _snip_status(app, snip_id) == "DELETE"
    assert client.delete(
        f"/api/v1/boards/{board_id}/directories/{directory['dir_id']}"
    ).status_code == 204
    assert client.delete(f"/api/v1/boards/{board_id}").status_code == 204


def test_item_api_rejects_invalid_forms_empty_patch_and_missing_revision(
    client: TestClient,
) -> None:
    """表单、空 PATCH 和缺失 If-Match 应使用稳定校验合同。"""

    board_id = client.post(
        "/api/v1/boards", json={"board_name": "Validation"}
    ).json()["board_id"]
    base_url = f"/api/v1/boards/{board_id}/items"
    create_url = f"{base_url}/files"

    empty_categories = _create_file_item(
        client,
        board_id,
        b"empty",
        categories=[],
    )
    mixed_all = _create_file_item(
        client,
        board_id,
        b"mixed",
        categories=["ALL", "DATA"],
    )
    missing_file = client.post(
        create_url,
        data={
            "item_name": "Paper",
            "finger_print": hashlib.sha256(b"text").hexdigest(),
            "size": "4",
        },
    )
    created_response = _create_file_item(client, board_id, b"text")
    assert created_response.status_code == 201
    created = created_response.json()
    empty_patch = client.patch(
        f"{base_url}/{created['item_id']}",
        json={},
        headers={"If-Match": created["revision"]},
    )
    missing_revision = client.delete(f"{base_url}/{created['item_id']}")

    assert empty_categories.status_code == 422
    assert empty_categories.json()["error"]["code"] == "INVALID_ITEM_FILE_REQUEST"
    assert mixed_all.status_code == 422
    assert mixed_all.json()["error"]["code"] == "INVALID_ITEM_FILE_REQUEST"
    assert missing_file.status_code == 422
    assert missing_file.json()["error"]["code"] == "INVALID_REQUEST"
    assert empty_patch.status_code == 422
    assert empty_patch.json()["error"]["code"] == "INVALID_ITEM_FILE_REQUEST"
    assert missing_revision.status_code == 422
    assert missing_revision.json()["error"]["code"] == "INVALID_REQUEST"
