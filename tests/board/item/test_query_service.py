"""ItemQueryService 组合树测试。"""

from datetime import datetime, timezone
from pathlib import Path

from underrevision.board.item.query_service import ItemQueryService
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


def test_tree_groups_active_items_and_hides_internal_root(tmp_path: Path) -> None:
    """组合树应稳定分组 ACTIVE Item，并隐藏根目录实现细节。"""

    database = SQLiteDB(tmp_path / "item-tree.db")
    initialize_board_schema(database)
    now = "2026-09-25T00:00:00+00:00"
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(
            Board("board-1", "Board", "dev123456"),
            Directory("root-1", "~/", None, "board-1", "dev123456"),
            now,
        )
        unit_of_work.directories.add(
            Directory("dir-b", "B", "root-1", "board-1", "dev123456"), now
        )
        unit_of_work.directories.add(
            Directory("dir-a", "A", "root-1", "board-1", "dev123456"), now
        )
        unit_of_work.directories.add(
            Directory("dir-child", "Child", "dir-a", "board-1", "dev123456"),
            now,
        )
        unit_of_work.snips.add(
            Snip(
                "snip-1",
                SnipType.FILE,
                SnipSource.LOCAL,
                "a" * 64,
                "paper.txt",
                4,
                "snip/files/paper.txt",
                SnipStatus.ACTIVE,
                datetime(2026, 9, 25, tzinfo=timezone.utc),
            )
        )
        for item_id, item_name, directory_id, status in (
            ("item-root", "Root", "root-1", ItemStatus.ACTIVE),
            ("item-z", "Zeta", "dir-a", ItemStatus.ACTIVE),
            ("item-a", "Alpha", "dir-a", ItemStatus.ACTIVE),
            ("item-deleted", "Deleted", "dir-b", ItemStatus.DELETE),
        ):
            unit_of_work.items.add(
                Item(
                    item_id,
                    item_name,
                    ItemSourceType.SNIP,
                    "snip-1",
                    (BoardCategory.ALL,),
                    directory_id,
                    "board-1",
                    "dev123456",
                    status,
                    f"revision-{item_id}",
                ),
                now,
            )
        unit_of_work.commit()

    tree = ItemQueryService(lambda: SQLiteUnitOfWork(database)).get_tree("board-1")

    assert [item.item_id for item in tree.root_items] == ["item-root"]
    assert tree.root_items[0].directory_id is None
    assert [directory.dir_name for directory in tree.directories] == ["A", "B"]
    assert [item.item_name for item in tree.directories[0].items] == ["Alpha", "Zeta"]
    assert tree.directories[0].parent_id is None
    assert tree.directories[0].children[0].dir_name == "Child"
    assert tree.directories[1].items == ()
