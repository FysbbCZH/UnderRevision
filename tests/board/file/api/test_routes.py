"""文件能力完全收口到 Item API 的集成测试。"""

from __future__ import annotations

import hashlib

from fastapi import FastAPI
from fastapi.testclient import TestClient


def _create_board(client: TestClient, name: str = "Files") -> str:
    """创建 API 测试 Board。"""

    response = client.post("/api/v1/boards", json={"board_name": name})
    assert response.status_code == 201
    return response.json()["board_id"]


def _finger_print(content: bytes) -> str:
    """计算 API 测试内容指纹。"""

    return hashlib.sha256(content).hexdigest()


def _create_item(
    client: TestClient,
    board_id: str,
    content: bytes,
    *,
    item_name: str,
    file_name: str,
    media_type: str = "text/plain",
):
    """使用 multipart Item 入口提交文件和元数据。"""

    return client.post(
        f"/api/v1/boards/{board_id}/items/files",
        data={
            "item_name": item_name,
            "finger_print": _finger_print(content),
            "size": str(len(content)),
        },
        files={"file": (file_name, content, media_type)},
    )


def test_item_create_reuses_file_and_supports_download(
    client: TestClient,
    event_logger,
) -> None:
    """一次 Item 请求应完成上传，后续请求复用 Snip 并可下载。"""

    board_id = _create_board(client)
    content = "测试内容".encode()

    event_logger.events.clear()
    first = _create_item(
        client,
        board_id,
        content,
        item_name="Paper 1",
        file_name="论文 空格.txt",
    )
    assert first.status_code == 201
    first_item = first.json()
    assert first_item["status"] == "ACTIVE"
    assert first_item["item_source_type"] == "SNIP"

    duplicate = _create_item(
        client,
        board_id,
        content,
        item_name="Paper 2",
        file_name="论文 空格.txt",
    )
    assert duplicate.status_code == 201
    assert duplicate.json()["item_id"] != first_item["item_id"]
    assert duplicate.json()["item_source_id"] == first_item["item_source_id"]
    event_codes = [event["event_code"] for event in event_logger.events]
    assert "object_storage.put.succeeded" in event_codes
    assert "file.prepare.succeeded" in event_codes
    assert "item.create.succeeded" in event_codes

    downloaded = client.get(
        f"/api/v1/boards/{board_id}/items/{first_item['item_id']}/content"
    )
    assert downloaded.status_code == 200
    assert downloaded.content == content
    assert downloaded.headers["content-length"] == str(len(content))
    assert "%E8%AE%BA%E6%96%87%20%E7%A9%BA%E6%A0%BC.txt" in downloaded.headers[
        "content-disposition"
    ]


def test_supported_binary_documents_upload_and_download_exact_bytes(
    client: TestClient,
) -> None:
    """PDF、DOC、DOCX 应忽略自报 MIME，并按格式返回原始字节。"""

    board_id = _create_board(client, "Binary documents")
    documents = (
        ("paper.pdf", b"%PDF-1.7\nbody", "text/plain", "application/pdf"),
        (
            "paper.doc",
            bytes.fromhex("D0 CF 11 E0 A1 B1 1A E1") + b"body",
            "application/octet-stream",
            "application/msword",
        ),
        (
            "paper.docx",
            b"PK\x03\x04archive",
            "application/zip",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    )

    for file_name, content, reported_type, expected_type in documents:
        created = _create_item(
            client,
            board_id,
            content,
            item_name=file_name,
            file_name=file_name,
            media_type=reported_type,
        )
        assert created.status_code == 201

        downloaded = client.get(
            f"/api/v1/boards/{board_id}/items/{created.json()['item_id']}/content"
        )
        assert downloaded.status_code == 200
        assert downloaded.content == content
        assert downloaded.headers["content-type"] == expected_type
        assert downloaded.headers["content-length"] == str(len(content))


def test_no_standalone_file_or_snip_routes(
    app: FastAPI,
    client: TestClient,
) -> None:
    """只允许 Item 命名空间内的文件类型入口，不暴露独立文件资源。"""

    board_id = _create_board(client)

    assert client.post("/api/v1/files").status_code == 404
    assert client.post(f"/api/v1/boards/{board_id}/items").status_code == 404
    assert client.post(f"/api/v1/boards/{board_id}/files/prepare").status_code == 404
    assert client.put(f"/api/v1/boards/{board_id}/files/x/content").status_code == 404
    assert client.get(f"/api/v1/boards/{board_id}/files/x").status_code == 404
    assert client.get("/api/v1/snips/x").status_code == 404
    exposed_paths = app.openapi()["paths"]
    assert f"/api/v1/boards/{{board_id}}/items/files" in exposed_paths
    assert "/api/v1/files" not in exposed_paths
    assert all("/snips" not in path for path in exposed_paths)


def test_global_snip_survives_deleting_one_board_reference(
    client: TestClient,
) -> None:
    """同一文件被两个 Board 引用时，删除一侧不得影响另一侧下载。"""

    first_board_id = _create_board(client, "First")
    second_board_id = _create_board(client, "Second")
    content = b"shared"
    first_item = _create_item(
        client,
        first_board_id,
        content,
        item_name="First",
        file_name="shared.txt",
    )
    second_item = _create_item(
        client,
        second_board_id,
        content,
        item_name="Second",
        file_name="shared.txt",
    )
    assert first_item.status_code == 201
    assert second_item.status_code == 201
    assert first_item.json()["item_source_id"] == second_item.json()["item_source_id"]

    first_item_id = first_item.json()["item_id"]
    deleted = client.delete(
        f"/api/v1/boards/{first_board_id}/items/{first_item_id}",
        headers={"If-Match": first_item.headers["etag"]},
    )
    assert deleted.status_code == 204
    assert client.delete(f"/api/v1/boards/{first_board_id}").status_code == 204

    second_item_id = second_item.json()["item_id"]
    downloaded = client.get(
        f"/api/v1/boards/{second_board_id}/items/{second_item_id}/content"
    )
    assert downloaded.status_code == 200
    assert downloaded.content == content


def test_file_errors_use_stable_item_contracts(client: TestClient) -> None:
    """文件名、元数据、完整性和文本错误应返回稳定错误码。"""

    board_id = _create_board(client)
    content = b"expected"
    base_url = f"/api/v1/boards/{board_id}/items/files"

    def upload(
        file_name: str,
        body: bytes,
        fingerprint: str,
        size: int,
        media_type: str = "text/plain",
    ):
        return client.post(
            base_url,
            data={
                "item_name": "Paper",
                "finger_print": fingerprint,
                "size": str(size),
            },
            files={"file": (file_name, body, media_type)},
        )

    unsafe = upload("../paper.txt", content, _finger_print(content), len(content))
    mismatch = upload("paper.txt", b"different", _finger_print(content), len(content))
    non_text = upload("binary.txt", b"\xff", _finger_print(b"\xff"), 1)
    fake_pdf_body = b"plain text"
    fake_pdf = upload(
        "paper.pdf",
        fake_pdf_body,
        _finger_print(fake_pdf_body),
        len(fake_pdf_body),
        "application/pdf",
    )
    bad_fingerprint = upload("paper.txt", content, "bad", len(content))

    assert unsafe.status_code == 422
    assert unsafe.json()["error"]["code"] == "INVALID_ITEM_FILE_REQUEST"
    assert mismatch.status_code == 422
    assert mismatch.json()["error"]["code"] == "FILE_INTEGRITY_MISMATCH"
    assert non_text.status_code == 422
    assert non_text.json()["error"]["code"] == "INVALID_ITEM_FILE_REQUEST"
    assert fake_pdf.status_code == 422
    assert fake_pdf.json()["error"]["code"] == "INVALID_ITEM_FILE_REQUEST"
    assert bad_fingerprint.status_code == 422
    assert bad_fingerprint.json()["error"]["code"] == "INVALID_ITEM_FILE_REQUEST"
