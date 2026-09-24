"""Item SQLite Repository 测试。"""

from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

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


def _database(tmp_path: Path) -> SQLiteDB:
    """创建含 Board、Snip 和 Item 的临时数据库。"""

    database = SQLiteDB(tmp_path / "items.db")
    initialize_board_schema(database)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(
            Board("board-1", "Board", "dev123456"),
            Directory("root-1", "~/", None, "board-1", "dev123456"),
            "2026-09-25T00:00:00+00:00",
        )
        unit_of_work.snips.add(
            Snip(
                "snip-1",
                SnipType.FILE,
                SnipSource.LOCAL,
                "a" * 64,
                "paper.txt",
                5,
                "snip/files/hash-paper.txt",
                SnipStatus.ACTIVE,
                datetime(2026, 9, 25, tzinfo=timezone.utc),
            )
        )
        unit_of_work.commit()
    return database


def _item(revision: str = "rev-1", name: str = "Paper") -> Item:
    """构造测试 Item。"""

    return Item(
        "item-1",
        name,
        ItemSourceType.SNIP,
        "snip-1",
        (BoardCategory.DATA, BoardCategory.REFERENCE),
        "root-1",
        "board-1",
        "dev123456",
        ItemStatus.ACTIVE,
        revision,
        {"language": "zh"},
    )


def test_item_repository_crud_and_revision_conditions(tmp_path: Path) -> None:
    """Item 应保存分类，并以 revision 保护修改和删除。"""

    database = _database(tmp_path)
    with SQLiteUnitOfWork(database, transaction_mode="IMMEDIATE") as unit_of_work:
        unit_of_work.items.add(_item(), "2026-09-25T00:00:01+00:00")
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        stored = unit_of_work.items.get_active("board-1", "dev123456", "item-1")
        assert stored == _item()
        assert unit_of_work.items.update_active(
            _item("rev-2", "Renamed"),
            "wrong",
            "2026-09-25T00:00:02+00:00",
        ) is None
        updated = unit_of_work.items.update_active(
            _item("rev-2", "Renamed"),
            "rev-1",
            "2026-09-25T00:00:02+00:00",
        )
        unit_of_work.commit()

    assert updated == _item("rev-2", "Renamed")
    with SQLiteUnitOfWork(database) as unit_of_work:
        assert not unit_of_work.items.mark_deleted(
            "board-1",
            "dev123456",
            "item-1",
            "wrong",
            "rev-3",
            "2026-09-25T00:00:03+00:00",
        )
        assert unit_of_work.items.mark_deleted(
            "board-1",
            "dev123456",
            "item-1",
            "rev-2",
            "rev-3",
            "2026-09-25T00:00:03+00:00",
        )
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.items.get_active(
            "board-1", "dev123456", "item-1"
        ) is None


def test_directory_tombstone_hides_item_and_allows_same_name(tmp_path: Path) -> None:
    """目录墓碑应隐藏其中 Item，并允许后续创建同名目录。"""

    database = _database(tmp_path)
    directory = Directory("dir-1", "Data", "root-1", "board-1", "dev123456")
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.directories.add(directory, "2026-09-25T00:00:01+00:00")
        item = replace(_item(), directory_id="dir-1")
        unit_of_work.items.add(item, "2026-09-25T00:00:01+00:00")
        unit_of_work.directories.delete(
            "board-1",
            "dev123456",
            "dir-1",
            "2026-09-25T00:00:02+00:00",
        )
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.items.list_active("board-1", "dev123456") == []
        unit_of_work.directories.add(
            Directory("dir-2", "Data", "root-1", "board-1", "dev123456"),
            "2026-09-25T00:00:03+00:00",
        )
        unit_of_work.commit()
