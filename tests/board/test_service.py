"""Board 业务服务测试。"""

from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from pathlib import Path

import pytest

from underrevision.board.errors import (
    BoardNotEmptyError,
    BoardNotFoundError,
    InvalidBoardNameError,
)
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


def _service(tmp_path: Path) -> tuple[BoardService, SQLiteDB]:
    """构造使用确定性 ID 和时钟的 Board service。"""

    database = SQLiteDB(tmp_path / "service.db")
    initialize_board_schema(database)
    ids: Iterator[str] = iter(
        [
            "board-1",
            "root-1",
            "board-2",
            "root-2",
            "board-3",
            "root-3",
        ]
    )
    factory: Callable[[], SQLiteUnitOfWork] = lambda: SQLiteUnitOfWork(database)
    service = BoardService(
        unit_of_work_factory=factory,
        id_factory=lambda: next(ids),
        clock=lambda: datetime(2026, 9, 22, 4, 0, tzinfo=timezone.utc),
    )
    return service, database


def test_create_list_get_and_rename_board(tmp_path: Path) -> None:
    """CRUD 主路径应保持名称、用户和根目录一致。"""

    service, _ = _service(tmp_path)

    created = service.create_board("  My Board  ")
    renamed = service.rename_board(created.board.board_id, "Renamed")
    listed = service.list_boards()
    loaded = service.get_board(created.board.board_id)

    assert created.board.board_name == "My Board"
    assert created.board.creator_id == "dev123456"
    assert created.root_directory_id == "root-1"
    assert renamed.board.board_name == "Renamed"
    assert listed == [renamed]
    assert loaded == renamed


def test_duplicate_names_are_allowed(tmp_path: Path) -> None:
    """Spec 未要求名称唯一，同名 Board 应拥有不同 ID。"""

    service, _ = _service(tmp_path)

    first = service.create_board("Same")
    second = service.create_board("Same")

    assert first.board.board_name == second.board.board_name
    assert first.board.board_id != second.board.board_id


@pytest.mark.parametrize("name", ["", "   ", "x" * 201])
def test_invalid_names_are_rejected(tmp_path: Path, name: str) -> None:
    """空名称和超长名称必须在持久化前被拒绝。"""

    service, _ = _service(tmp_path)

    with pytest.raises(InvalidBoardNameError):
        service.create_board(name)

    assert service.list_boards() == []


def test_missing_board_operations_raise_not_found(tmp_path: Path) -> None:
    """查询、改名和删除不可见 Board 均返回同一领域错误。"""

    service, _ = _service(tmp_path)

    with pytest.raises(BoardNotFoundError):
        service.get_board("missing")
    with pytest.raises(BoardNotFoundError):
        service.rename_board("missing", "Name")
    with pytest.raises(BoardNotFoundError):
        service.delete_board("missing")


def test_delete_empty_board(tmp_path: Path) -> None:
    """空 Board 删除后应无法读取。"""

    service, _ = _service(tmp_path)
    created = service.create_board("Disposable")

    service.delete_board(created.board.board_id)

    with pytest.raises(BoardNotFoundError):
        service.get_board(created.board.board_id)


def test_delete_non_empty_board_is_rejected(tmp_path: Path) -> None:
    """存在额外目录时删除必须失败且保留原数据。"""

    service, database = _service(tmp_path)
    created = service.create_board("Protected")
    connection = database.connect()
    try:
        connection.execute("BEGIN")
        connection.execute(
            """
            INSERT INTO directories (
                directory_id, board_id, parent_directory_id,
                directory_name, creator_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "child-1",
                created.board.board_id,
                created.root_directory_id,
                "Child",
                created.board.creator_id,
                "2026-09-22T04:00:00+00:00",
            ),
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(BoardNotEmptyError):
        service.delete_board(created.board.board_id)

    assert service.get_board(created.board.board_id) == created


def test_delete_board_checks_active_items_and_preserves_global_snip(
    tmp_path: Path,
) -> None:
    """活动 Item 阻止删除；Item 墓碑可清理但全局 Snip 必须保留。"""

    service, database = _service(tmp_path)
    created = service.create_board("Protected by item")
    board_id = created.board.board_id
    with SQLiteUnitOfWork(database) as unit_of_work:
        snip = Snip(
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
        unit_of_work.snips.add(snip)
        unit_of_work.items.add(
            Item(
                "item-1",
                "Paper",
                ItemSourceType.SNIP,
                snip.snip_id,
                (BoardCategory.ALL,),
                created.root_directory_id,
                board_id,
                "dev123456",
                ItemStatus.ACTIVE,
                "revision-1",
            ),
            "2026-09-22T00:00:00+00:00",
        )
        unit_of_work.commit()

    with pytest.raises(BoardNotEmptyError):
        service.delete_board(board_id)

    connection = database.connect()
    try:
        connection.execute("BEGIN")
        connection.execute("UPDATE items SET status = 'DELETE' WHERE board_id = ?", (board_id,))
        connection.commit()
    finally:
        connection.close()
    service.delete_board(board_id)
    connection = database.connect()
    try:
        assert connection.execute(
            "SELECT COUNT(*) AS count FROM items WHERE board_id = ?", (board_id,)
        ).fetchone()["count"] == 0
        assert connection.execute(
            "SELECT status FROM snips WHERE snip_id = ?", (snip.snip_id,)
        ).fetchone()["status"] == "ACTIVE"
    finally:
        connection.close()
