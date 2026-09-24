"""DirectoryService 领域规则测试。"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from underrevision.board.directory.errors import (
    DirectoryCycleError,
    DirectoryDepthExceededError,
    DirectoryNameConflictError,
    DirectoryNotFoundError,
    InvalidDirectoryRequestError,
)
from underrevision.board.directory.service import DirectoryService
from underrevision.board.errors import BoardNotFoundError
from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.board.persistence.sqlite.unit_of_work import SQLiteUnitOfWork
from underrevision.board.service import BoardService
from underrevision.database.sqlite import SQLiteDB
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


def _services(
    tmp_path: Path,
    max_depth: int = 20,
) -> tuple[BoardService, DirectoryService, SQLiteDB]:
    """创建共享同一临时数据库的 Board 与 Directory service。"""

    database = SQLiteDB(tmp_path / "service.db")
    initialize_board_schema(database)
    board_ids = iter(["board-1", "root-1", "board-2", "root-2"])
    directory_ids = (f"dir-{index}" for index in range(1, 100))
    factory = lambda: SQLiteUnitOfWork(database)
    clock = lambda: datetime(2026, 9, 22, tzinfo=timezone.utc)
    board_service = BoardService(factory, id_factory=lambda: next(board_ids), clock=clock)
    directory_service = DirectoryService(
        factory,
        max_directory_depth=max_depth,
        id_factory=lambda: next(directory_ids),
        clock=clock,
    )
    return board_service, directory_service, database


def test_directory_crud_and_stable_tree(tmp_path: Path) -> None:
    """创建、查询、改名、移动、树查询和递归删除应形成闭环。"""

    boards, directories, _ = _services(tmp_path)
    board = boards.create_board("Board")
    parent = directories.create_directory(board.board.board_id, "  Parent  ")
    child = directories.create_directory(board.board.board_id, "Child", parent.dir_id)
    another = directories.create_directory(board.board.board_id, "Another")

    assert parent.dir_name == "Parent"
    assert parent.parent_id is None
    assert directories.get_directory(board.board.board_id, child.dir_id) == child
    tree = directories.list_directory_tree(board.board.board_id)
    assert [node.dir_name for node in tree] == ["Another", "Parent"]
    assert tree[0].parent_id is None
    assert tree[1].children[0].dir_id == child.dir_id

    moved = directories.update_directory(
        board.board.board_id,
        child.dir_id,
        dir_name="Renamed",
        parent_id=None,
    )
    assert moved.dir_name == "Renamed"
    assert moved.parent_id is None

    directories.delete_directory(board.board.board_id, parent.dir_id)
    remaining = directories.list_directory_tree(board.board.board_id)
    assert [node.dir_name for node in remaining] == ["Another", "Renamed"]
    directories.delete_directory(board.board.board_id, another.dir_id)
    directories.delete_directory(board.board.board_id, moved.dir_id)
    assert directories.list_directory_tree(board.board.board_id) == ()


def test_directory_delete_tombstones_subtree_items_and_allows_same_name(
    tmp_path: Path,
) -> None:
    """删除目录应原子墓碑后代与 Item，同时允许重建同名目录。"""

    boards, directories, database = _services(tmp_path)
    board = boards.create_board("Board")
    parent = directories.create_directory(board.board.board_id, "Data")
    child = directories.create_directory(board.board.board_id, "Child", parent.dir_id)
    with SQLiteUnitOfWork(database) as unit_of_work:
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
                datetime(2026, 9, 22, tzinfo=timezone.utc),
            )
        )
        for item_id, directory_id in (("item-parent", parent.dir_id), ("item-child", child.dir_id)):
            unit_of_work.items.add(
                Item(
                    item_id,
                    item_id,
                    ItemSourceType.SNIP,
                    "snip-1",
                    (BoardCategory.ALL,),
                    directory_id,
                    board.board.board_id,
                    "dev123456",
                    ItemStatus.ACTIVE,
                    "old-revision",
                ),
                "2026-09-22T00:00:00+00:00",
            )
        unit_of_work.commit()

    directories.delete_directory(board.board.board_id, parent.dir_id)

    connection = database.connect()
    try:
        rows = connection.execute(
            "SELECT directory_id, deleted_at FROM directories WHERE parent_directory_id IS NOT NULL"
        ).fetchall()
        items = connection.execute(
            "SELECT status, revision FROM items ORDER BY item_id"
        ).fetchall()
    finally:
        connection.close()
    assert {row["directory_id"] for row in rows} == {parent.dir_id, child.dir_id}
    assert all(row["deleted_at"] == "2026-09-22T00:00:00+00:00" for row in rows)
    assert all(row["status"] == "DELETE" for row in items)
    assert all(row["revision"] != "old-revision" for row in items)
    assert directories.list_directory_tree(board.board.board_id) == ()
    recreated = directories.create_directory(board.board.board_id, "Data")
    assert recreated.dir_name == "Data"


def test_directory_delete_rolls_back_item_tombstones_on_failure(tmp_path: Path) -> None:
    """目录墓碑写入失败时，同事务内 Item 状态也必须回滚。"""

    boards, directories, database = _services(tmp_path)
    board = boards.create_board("Board")
    directory = directories.create_directory(board.board.board_id, "Data")
    with SQLiteUnitOfWork(database) as unit_of_work:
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
                datetime(2026, 9, 22, tzinfo=timezone.utc),
            )
        )
        unit_of_work.items.add(
            Item(
                "item-1",
                "Paper",
                ItemSourceType.SNIP,
                "snip-1",
                (BoardCategory.ALL,),
                directory.dir_id,
                board.board.board_id,
                "dev123456",
                ItemStatus.ACTIVE,
                "revision-1",
            ),
            "2026-09-22T00:00:00+00:00",
        )
        unit_of_work.commit()
    connection = database.connect()
    try:
        connection.execute(
            """
            CREATE TRIGGER fail_directory_tombstone
            BEFORE UPDATE OF deleted_at ON directories
            WHEN NEW.directory_id = 'dir-1'
            BEGIN
                SELECT RAISE(ABORT, 'forced tombstone failure');
            END
            """
        )
    finally:
        connection.close()

    with pytest.raises(sqlite3.IntegrityError, match="forced tombstone failure"):
        directories.delete_directory(board.board.board_id, directory.dir_id)

    with SQLiteUnitOfWork(database) as unit_of_work:
        item = unit_of_work.items.get_active(
            board.board.board_id,
            "dev123456",
            "item-1",
        )
        stored_directory = unit_of_work.directories.get(
            board.board.board_id,
            "dev123456",
            directory.dir_id,
        )
    assert item is not None and item.revision == "revision-1"
    assert stored_directory is not None


def test_directory_name_conflicts_are_scoped_to_parent(tmp_path: Path) -> None:
    """同级同名应冲突，不同父目录同名应允许。"""

    boards, directories, _ = _services(tmp_path)
    board = boards.create_board("Board")
    first = directories.create_directory(board.board.board_id, "Same")
    parent = directories.create_directory(board.board.board_id, "Parent")
    nested = directories.create_directory(board.board.board_id, "Same", parent.dir_id)

    with pytest.raises(DirectoryNameConflictError):
        directories.create_directory(board.board.board_id, " Same ")
    with pytest.raises(DirectoryNameConflictError):
        directories.update_directory(
            board.board.board_id,
            nested.dir_id,
            parent_id=None,
        )
    assert directories.update_directory(
        board.board.board_id,
        first.dir_id,
        dir_name="Same",
    ) == first


def test_directory_move_rejects_cycles_and_cross_board_parent(tmp_path: Path) -> None:
    """移动不得形成环，也不得引用其他 Board 的目录。"""

    boards, directories, _ = _services(tmp_path)
    first_board = boards.create_board("First")
    second_board = boards.create_board("Second")
    parent = directories.create_directory(first_board.board.board_id, "Parent")
    child = directories.create_directory(
        first_board.board.board_id,
        "Child",
        parent.dir_id,
    )
    foreign = directories.create_directory(second_board.board.board_id, "Foreign")

    with pytest.raises(DirectoryCycleError):
        directories.update_directory(
            first_board.board.board_id,
            parent.dir_id,
            parent_id=child.dir_id,
        )
    with pytest.raises(DirectoryCycleError):
        directories.update_directory(
            first_board.board.board_id,
            parent.dir_id,
            parent_id=parent.dir_id,
        )
    with pytest.raises(DirectoryNotFoundError):
        directories.update_directory(
            first_board.board.board_id,
            parent.dir_id,
            parent_id=foreign.dir_id,
        )


def test_directory_depth_checks_create_and_whole_moved_subtree(tmp_path: Path) -> None:
    """创建和移动都必须按整棵子树校验最大深度。"""

    boards, directories, _ = _services(tmp_path, max_depth=3)
    board = boards.create_board("Board")
    level_one = directories.create_directory(board.board.board_id, "L1")
    level_two = directories.create_directory(
        board.board.board_id,
        "L2",
        level_one.dir_id,
    )
    level_three = directories.create_directory(
        board.board.board_id,
        "L3",
        level_two.dir_id,
    )
    with pytest.raises(DirectoryDepthExceededError):
        directories.create_directory(
            board.board.board_id,
            "L4",
            level_three.dir_id,
        )

    target = directories.create_directory(board.board.board_id, "Target")
    with pytest.raises(DirectoryDepthExceededError):
        directories.update_directory(
            board.board.board_id,
            level_one.dir_id,
            parent_id=target.dir_id,
        )
    assert directories.get_directory(board.board.board_id, level_one.dir_id) == level_one


@pytest.mark.parametrize("name", ["", "   ", "x" * 201])
def test_invalid_directory_names_are_rejected(tmp_path: Path, name: str) -> None:
    """空目录名称和超长名称必须在持久化前被拒绝。"""

    boards, directories, _ = _services(tmp_path)
    board = boards.create_board("Board")

    with pytest.raises(InvalidDirectoryRequestError):
        directories.create_directory(board.board.board_id, name)
    assert directories.list_directory_tree(board.board.board_id) == ()


def test_root_and_invisible_resources_are_not_operable(tmp_path: Path) -> None:
    """根目录、其他 Board 目录和缺失 Board 均不得泄露。"""

    boards, directories, _ = _services(tmp_path)
    board = boards.create_board("Board")

    with pytest.raises(DirectoryNotFoundError):
        directories.get_directory(board.board.board_id, board.root_directory_id)
    with pytest.raises(DirectoryNotFoundError):
        directories.delete_directory(board.board.board_id, board.root_directory_id)
    with pytest.raises(DirectoryNotFoundError):
        directories.create_directory(
            board.board.board_id,
            "Explicit Root Child",
            board.root_directory_id,
        )
    with pytest.raises(InvalidDirectoryRequestError):
        directories.update_directory(board.board.board_id, "missing")
    with pytest.raises(BoardNotFoundError):
        directories.list_directory_tree("missing-board")


def test_corrupted_directory_graph_is_not_partially_returned(tmp_path: Path) -> None:
    """无法从根到达的循环结构应整体失败，而不是返回不完整目录树。"""

    boards, directories, database = _services(tmp_path)
    board = boards.create_board("Board")
    parent = directories.create_directory(board.board.board_id, "Parent")
    child = directories.create_directory(
        board.board.board_id,
        "Child",
        parent.dir_id,
    )
    connection = database.connect()
    try:
        connection.execute("BEGIN")
        connection.execute(
            "UPDATE directories SET parent_directory_id = ? WHERE directory_id = ?",
            (child.dir_id, parent.dir_id),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(RuntimeError, match="无法从根目录到达"):
        directories.list_directory_tree(board.board.board_id)
