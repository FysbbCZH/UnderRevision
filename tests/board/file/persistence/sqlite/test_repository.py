"""全局 Snip SQLite Repository 测试。"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from underrevision.board.file.ports.repository import SnipObjectKeyConflictError
from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.board.persistence.sqlite.unit_of_work import SQLiteUnitOfWork
from underrevision.database.sqlite import SQLiteDB
from underrevision.models.board.board import Board
from underrevision.models.board.directory import Directory
from underrevision.models.board.item import (
    BoardCategory,
    Item,
    ItemSourceType,
    ItemStatus,
)
from underrevision.models.board.snip import (
    Snip,
    SnipSource,
    SnipStatus,
    SnipType,
)


NOW = datetime(2026, 9, 25, tzinfo=timezone.utc)


def _snip(
    snip_id: str,
    object_key: str = "snip/files/hash-paper.txt",
    status: SnipStatus = SnipStatus.ACTIVE,
) -> Snip:
    """构造具有稳定对象身份的测试 Snip。"""

    return Snip(
        snip_id,
        SnipType.FILE,
        SnipSource.LOCAL,
        "b" * 64,
        "paper.txt",
        5,
        object_key,
        status,
        NOW,
    )


def _database(tmp_path: Path) -> SQLiteDB:
    """创建含两个 Board 的临时数据库。"""

    database = SQLiteDB(tmp_path / "snips.db")
    initialize_board_schema(database)
    with SQLiteUnitOfWork(database) as unit_of_work:
        for suffix in ("1", "2"):
            board_id = f"board-{suffix}"
            unit_of_work.boards.add(
                Board(board_id, f"Board {suffix}", "dev123456"),
                Directory(f"root-{suffix}", "~/", None, board_id, "dev123456"),
                NOW.isoformat(),
            )
        unit_of_work.commit()
    return database


def test_live_object_key_is_globally_unique(tmp_path: Path) -> None:
    """非 DELETE Snip 的 object key 在所有 Board 之间全局唯一。"""

    database = _database(tmp_path)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.snips.add(_snip("snip-1"))
        with pytest.raises(SnipObjectKeyConflictError):
            unit_of_work.snips.add(_snip("snip-duplicate"))

    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.snips.add(_snip("snip-deleted", status=SnipStatus.DELETE))
        unit_of_work.commit()


def test_global_lookup_transition_and_cleanup_queries(tmp_path: Path) -> None:
    """全局查询、状态条件和清理候选应形成稳定闭环。"""

    database = _database(tmp_path)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.snips.add(_snip("snip-1", status=SnipStatus.REVOKE))
        assert unit_of_work.snips.transition(
            "snip-1",
            (SnipStatus.REVOKE,),
            SnipStatus.ACTIVE,
            "2026-09-25T00:00:02+00:00",
        )
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        stored = unit_of_work.snips.get_by_object_identity(
            "snip/files/hash-paper.txt",
            "b" * 64,
        )
        by_key = unit_of_work.snips.get_by_object_key(
            "snip/files/hash-paper.txt"
        )
        candidates = unit_of_work.snips.list_status_before(
            SnipStatus.ACTIVE,
            "2026-09-25T00:00:03+00:00",
            10,
        )
    assert stored is not None and stored.status is SnipStatus.ACTIVE
    assert by_key == stored
    assert [candidate.snip_id for candidate in candidates] == ["snip-1"]


def test_active_item_reference_is_global(tmp_path: Path) -> None:
    """任意 Board 的 ACTIVE Item 都应阻止 Snip 被判定为零引用。"""

    database = _database(tmp_path)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.snips.add(_snip("snip-1"))
        unit_of_work.items.add(
            Item(
                "item-1",
                "Paper",
                ItemSourceType.SNIP,
                "snip-1",
                (BoardCategory.ALL,),
                "root-2",
                "board-2",
                "dev123456",
                ItemStatus.ACTIVE,
                "revision-1",
            ),
            NOW.isoformat(),
        )
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.snips.has_active_item_references("snip-1")
