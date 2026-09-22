"""Board 模块拥有的 SQLite schema。"""

from underrevision.persistence.db import DBBase


BOARD_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS boards (
    board_id TEXT PRIMARY KEY,
    board_name TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS directories (
    directory_id TEXT PRIMARY KEY,
    board_id TEXT NOT NULL,
    parent_directory_id TEXT NULL,
    directory_name TEXT NOT NULL,
    creator_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (board_id) REFERENCES boards(board_id) ON DELETE CASCADE,
    FOREIGN KEY (parent_directory_id)
        REFERENCES directories(directory_id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_directories_board_root
ON directories(board_id)
WHERE parent_directory_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_directories_sibling_name
ON directories(board_id, parent_directory_id, directory_name)
WHERE parent_directory_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS ix_boards_creator_created
ON boards(creator_id, created_at DESC, board_id ASC);

UPDATE directories
SET directory_name = '~/'
WHERE parent_directory_id IS NULL AND directory_name <> '~/';
"""


def initialize_board_schema(database: DBBase) -> None:
    """幂等创建 Board 与目录表以及必要索引。"""

    connection = database.connect()
    try:
        connection.executescript(BOARD_SCHEMA_SQL)
    finally:
        connection.close()
