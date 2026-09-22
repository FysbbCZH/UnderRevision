"""SQLite Directory Repository 集成测试。"""

from pathlib import Path

import pytest

from underrevision.board.directory.errors import DirectoryNameConflictError
from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.board.persistence.sqlite.unit_of_work import SQLiteUnitOfWork
from underrevision.database.sqlite import SQLiteDB
from underrevision.models.board.board import Board
from underrevision.models.board.directory import Directory


def _database(tmp_path: Path) -> SQLiteDB:
    """创建包含一个 Board 和根目录的临时数据库。"""

    database = SQLiteDB(tmp_path / "directory.db")
    initialize_board_schema(database)
    board = Board("board-1", "Board", "dev123456")
    root = Directory("root-1", "~/", None, board.board_id, board.creator_id)
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(board, root, "2026-09-22T00:00:00+00:00")
        unit_of_work.commit()
    return database


def test_directory_repository_crud_and_recursive_delete(tmp_path: Path) -> None:
    """目录 Repository 应支持稳定查询、更新和递归删除。"""

    database = _database(tmp_path)
    parent = Directory("parent", "Parent", "root-1", "board-1", "dev123456")
    child = Directory("child", "Child", "parent", "board-1", "dev123456")
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.directories.add(parent, "2026-09-22T00:00:01+00:00")
        unit_of_work.directories.add(child, "2026-09-22T00:00:02+00:00")
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.directories.get_root("board-1", "dev123456") == Directory(
            "root-1", "~/", None, "board-1", "dev123456"
        )
        assert unit_of_work.directories.get("board-1", "dev123456", "child") == child
        assert [item.dir_id for item in unit_of_work.directories.list_all(
            "board-1", "dev123456"
        )] == ["child", "parent", "root-1"]
        updated = unit_of_work.directories.update(
            "board-1", "dev123456", "child", "Renamed", "parent"
        )
        unit_of_work.commit()

    assert updated == Directory(
        "child", "Renamed", "parent", "board-1", "dev123456"
    )
    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.directories.delete(
            "board-1", "dev123456", "parent"
        )
        unit_of_work.commit()
    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.directories.get("board-1", "dev123456", "parent") is None
        assert unit_of_work.directories.get("board-1", "dev123456", "child") is None


def test_directory_repository_rolls_back_and_filters_resources(tmp_path: Path) -> None:
    """未提交写入应回滚，跨用户和根目录写操作应被拒绝。"""

    database = _database(tmp_path)
    directory = Directory("dir-1", "Draft", "root-1", "board-1", "dev123456")
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.directories.add(directory, "2026-09-22T00:00:01+00:00")

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.directories.get("board-1", "dev123456", "dir-1") is None
        assert unit_of_work.directories.get_root("board-1", "other-user") is None
        assert not unit_of_work.directories.delete(
            "board-1", "dev123456", "root-1"
        )


def test_directory_repository_maps_sibling_name_conflict(tmp_path: Path) -> None:
    """并发兜底唯一约束应转换为稳定领域错误。"""

    database = _database(tmp_path)
    first = Directory("first", "Same", "root-1", "board-1", "dev123456")
    second = Directory("second", "Same", "root-1", "board-1", "dev123456")
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.directories.add(first, "2026-09-22T00:00:01+00:00")
        with pytest.raises(DirectoryNameConflictError):
            unit_of_work.directories.add(second, "2026-09-22T00:00:02+00:00")
