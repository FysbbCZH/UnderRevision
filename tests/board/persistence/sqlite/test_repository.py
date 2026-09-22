"""SQLite Board Repository 集成测试。"""

import sqlite3
from pathlib import Path

import pytest

from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.board.persistence.sqlite.unit_of_work import SQLiteUnitOfWork
from underrevision.database.sqlite import SQLiteDB
from underrevision.models.board.board import Board, Directory


def _database(tmp_path: Path) -> SQLiteDB:
    """创建已初始化的临时 SQLite 数据库。"""

    database = SQLiteDB(tmp_path / "test.db")
    initialize_board_schema(database)
    return database


def _aggregate(suffix: str, name: str = "Board") -> tuple[Board, Directory]:
    """创建测试用 Board 与根目录。"""

    board = Board(
        board_id=f"board-{suffix}",
        board_name=name,
        creator_id="dev123456",
    )
    directory = Directory(
        directory_id=f"root-{suffix}",
        directory_name="/",
        parent_directory_id=None,
        board_id=board.board_id,
        creator_id=board.creator_id,
    )
    return board, directory


def test_add_and_get_board_with_root(tmp_path: Path) -> None:
    """Board 和根目录应在同一提交后可被读取。"""

    database = _database(tmp_path)
    board, root = _aggregate("1")

    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(board, root, "2026-09-22T00:00:00+00:00")
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        record = unit_of_work.boards.get(board.board_id, board.creator_id)

    assert record is not None
    assert record.board == board
    assert record.root_directory_id == root.directory_id


def test_uncommitted_transaction_rolls_back(tmp_path: Path) -> None:
    """未显式提交的写入不得泄漏到数据库。"""

    database = _database(tmp_path)
    board, root = _aggregate("rollback")

    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(board, root, "2026-09-22T00:00:00+00:00")

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.boards.get(board.board_id, board.creator_id) is None


def test_list_is_stable_and_filtered_by_creator(tmp_path: Path) -> None:
    """列表应按时间倒序，并且隔离其他创建人。"""

    database = _database(tmp_path)
    older, older_root = _aggregate("older", "Older")
    newer, newer_root = _aggregate("newer", "Newer")
    foreign = Board("foreign", "Foreign", "another-user")
    foreign_root = Directory("foreign-root", "/", None, "foreign", "another-user")

    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(older, older_root, "2026-09-21T00:00:00+00:00")
        unit_of_work.boards.add(newer, newer_root, "2026-09-22T00:00:00+00:00")
        unit_of_work.boards.add(foreign, foreign_root, "2026-09-23T00:00:00+00:00")
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        records = unit_of_work.boards.list_all("dev123456")

    assert [record.board.board_id for record in records] == ["board-newer", "board-older"]


def test_update_name_and_delete_board(tmp_path: Path) -> None:
    """名称修改应持久化，删除应同时清理根目录。"""

    database = _database(tmp_path)
    board, root = _aggregate("mutable")
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(board, root, "2026-09-22T00:00:00+00:00")
        unit_of_work.commit()

    with SQLiteUnitOfWork(database) as unit_of_work:
        updated = unit_of_work.boards.update_name(
            board.board_id,
            board.creator_id,
            "Renamed",
            "2026-09-22T01:00:00+00:00",
        )
        unit_of_work.commit()
    assert updated is not None
    assert updated.board.board_name == "Renamed"

    with SQLiteUnitOfWork(database) as unit_of_work:
        assert unit_of_work.boards.delete(board.board_id, board.creator_id)
        unit_of_work.commit()

    connection = database.connect()
    try:
        assert connection.execute("SELECT COUNT(*) FROM boards").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM directories").fetchone()[0] == 0
    finally:
        connection.close()


def test_unique_root_directory_constraint(tmp_path: Path) -> None:
    """同一 Board 不得出现第二个根目录。"""

    database = _database(tmp_path)
    board, root = _aggregate("unique")
    with SQLiteUnitOfWork(database) as unit_of_work:
        unit_of_work.boards.add(board, root, "2026-09-22T00:00:00+00:00")
        unit_of_work.commit()

    connection = database.connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO directories (
                    directory_id, board_id, parent_directory_id,
                    directory_name, creator_id, created_at
                ) VALUES (?, ?, NULL, '/', ?, ?)
                """,
                (
                    "another-root",
                    board.board_id,
                    board.creator_id,
                    "2026-09-22T00:00:00+00:00",
                ),
            )
    finally:
        connection.rollback()
        connection.close()
