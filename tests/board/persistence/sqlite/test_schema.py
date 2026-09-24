"""Board 聚合 SQLite schema 兼容迁移测试。"""

from pathlib import Path

import pytest

from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.database.sqlite import SQLiteDB


OLD_SCHEMA = """
CREATE TABLE boards (
    board_id TEXT PRIMARY KEY,
    board_name TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE directories (
    directory_id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    parent_directory_id TEXT NULL,
    directory_name TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    deleted_at TEXT NULL
);
CREATE TABLE snips (
    snip_id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    type TEXT NOT NULL,
    source TEXT NOT NULL,
    finger_print TEXT NOT NULL,
    name TEXT NOT NULL,
    size INTEGER NOT NULL,
    object_key TEXT NOT NULL,
    status TEXT NOT NULL,
    update_at TEXT NOT NULL
);
CREATE TABLE items (
    item_id TEXT PRIMARY KEY,
    item_name TEXT NOT NULL,
    item_source_type TEXT NOT NULL,
    item_source_id TEXT NOT NULL,
    directory_id TEXT NOT NULL,
    board_id TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    status TEXT NOT NULL,
    revision TEXT NOT NULL,
    extra_params TEXT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE item_categories (
    item_id TEXT NOT NULL,
    category TEXT NOT NULL,
    PRIMARY KEY (item_id, category)
);
"""


def _legacy_database(tmp_path: Path, duplicate_key: bool = False) -> SQLiteDB:
    """创建包含 Board 作用域 Snip 的旧数据库。"""

    database = SQLiteDB(tmp_path / "legacy.db")
    connection = database.connect()
    try:
        connection.executescript(OLD_SCHEMA)
        for suffix in ("1", "2"):
            board_id = f"board-{suffix}"
            root_id = f"root-{suffix}"
            connection.execute(
                "INSERT INTO boards VALUES (?, ?, ?, ?, ?)",
                (board_id, board_id, "dev123456", "2026-09-25", "2026-09-25"),
            )
            connection.execute(
                "INSERT INTO directories VALUES (?, ?, NULL, '~/', ?, ?, NULL)",
                (root_id, board_id, "dev123456", "2026-09-25"),
            )
        connection.execute(
            "INSERT INTO snips VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "snip-1",
                "board-1",
                "FILE",
                "LOCAL",
                "a" * 64,
                "paper.txt",
                4,
                "boards/board-1/snip/files/a-paper.txt",
                "PENDING",
                "2026-09-25T00:00:00+00:00",
            ),
        )
        connection.execute(
            "INSERT INTO items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)",
            (
                "item-1",
                "Paper",
                "SNIP",
                "snip-1",
                "root-1",
                "board-1",
                "dev123456",
                "ACTIVE",
                "revision-1",
                "2026-09-25",
                "2026-09-25",
            ),
        )
        connection.execute(
            "INSERT INTO item_categories VALUES ('item-1', 'ALL')"
        )
        if duplicate_key:
            connection.execute(
                "INSERT INTO snips VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    "snip-2",
                    "board-2",
                    "FILE",
                    "LOCAL",
                    "a" * 64,
                    "paper.txt",
                    4,
                    "boards/board-1/snip/files/a-paper.txt",
                    "ACTIVE",
                    "2026-09-25T00:00:00+00:00",
                ),
            )
        connection.commit()
    finally:
        connection.close()
    return database


def test_schema_migrates_global_snips_and_preserves_items(tmp_path: Path) -> None:
    """迁移应移除 board_id、保留关联并把历史 PENDING 转为 REVOKE。"""

    database = _legacy_database(tmp_path)

    initialize_board_schema(database)
    initialize_board_schema(database)

    connection = database.connect()
    try:
        columns = connection.execute("PRAGMA table_info(snips)").fetchall()
        snip = connection.execute("SELECT * FROM snips").fetchone()
        item = connection.execute("SELECT * FROM items").fetchone()
        category = connection.execute("SELECT * FROM item_categories").fetchone()
        violations = connection.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        connection.close()
    assert "board_id" not in {row["name"] for row in columns}
    assert snip["status"] == "REVOKE"
    assert snip["object_key"] == "boards/board-1/snip/files/a-paper.txt"
    assert item["item_source_id"] == "snip-1"
    assert category["category"] == "ALL"
    assert violations == []


def test_schema_rejects_duplicate_live_object_keys(tmp_path: Path) -> None:
    """旧数据违反全局 object key 唯一性时必须停止而非静默合并。"""

    database = _legacy_database(tmp_path, duplicate_key=True)

    with pytest.raises(RuntimeError, match="重复的非 DELETE object_key"):
        initialize_board_schema(database)

    connection = database.connect()
    try:
        columns = connection.execute("PRAGMA table_info(snips)").fetchall()
    finally:
        connection.close()
    assert "board_id" in {row["name"] for row in columns}
