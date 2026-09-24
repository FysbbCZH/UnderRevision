"""Board 聚合拥有的 SQLite schema 与幂等迁移。"""

from underrevision.persistence.db import DBBase, DBConnection


BASE_SCHEMA_SQL = """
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
    deleted_at TEXT NULL,
    FOREIGN KEY (board_id) REFERENCES boards(board_id) ON DELETE CASCADE,
    FOREIGN KEY (parent_directory_id)
        REFERENCES directories(directory_id) ON DELETE CASCADE
);
"""


DEPENDENT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS snips (
    snip_id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    source TEXT NOT NULL,
    finger_print TEXT NOT NULL,
    name TEXT NOT NULL,
    size INTEGER NOT NULL CHECK (size >= 0),
    object_key TEXT NOT NULL,
    status TEXT NOT NULL,
    update_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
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
    updated_at TEXT NOT NULL,
    FOREIGN KEY (item_source_id) REFERENCES snips(snip_id),
    FOREIGN KEY (directory_id) REFERENCES directories(directory_id),
    FOREIGN KEY (board_id) REFERENCES boards(board_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS item_categories (
    item_id TEXT NOT NULL,
    category TEXT NOT NULL,
    PRIMARY KEY (item_id, category),
    FOREIGN KEY (item_id) REFERENCES items(item_id) ON DELETE CASCADE
);

DROP INDEX IF EXISTS ux_directories_sibling_name;
CREATE UNIQUE INDEX ux_directories_sibling_name
ON directories(board_id, parent_directory_id, directory_name)
WHERE parent_directory_id IS NOT NULL AND deleted_at IS NULL;

DROP INDEX IF EXISTS ux_directories_board_root;
CREATE UNIQUE INDEX ux_directories_board_root
ON directories(board_id)
WHERE parent_directory_id IS NULL AND deleted_at IS NULL;

CREATE INDEX IF NOT EXISTS ix_boards_creator_created
ON boards(creator_id, created_at DESC, board_id ASC);

DROP INDEX IF EXISTS ux_snips_board_fingerprint_live;
CREATE UNIQUE INDEX IF NOT EXISTS ux_snips_object_key_live
ON snips(object_key)
WHERE status <> 'DELETE';

CREATE INDEX IF NOT EXISTS ix_snips_fingerprint
ON snips(finger_print);

CREATE INDEX IF NOT EXISTS ix_snips_status_updated
ON snips(status, update_at, snip_id);

CREATE INDEX IF NOT EXISTS ix_items_board_directory_status
ON items(board_id, directory_id, status, item_id);

UPDATE directories
SET directory_name = '~/'
WHERE parent_directory_id IS NULL
  AND deleted_at IS NULL
  AND directory_name <> '~/';
"""


def initialize_board_schema(database: DBBase) -> None:
    """幂等创建 Board 聚合表，并执行受控的兼容迁移。"""

    connection = database.connect()
    try:
        connection.executescript(BASE_SCHEMA_SQL)
        _ensure_directory_tombstone_column(connection)
        _migrate_board_scoped_snips(connection)
        connection.executescript(DEPENDENT_SCHEMA_SQL)
        _assert_foreign_keys(connection)
    finally:
        connection.close()


def _ensure_directory_tombstone_column(connection: DBConnection) -> None:
    """为旧版本 directories 表补充 deleted_at，不改动现有数据。"""

    columns = connection.execute("PRAGMA table_info(directories)").fetchall()
    if any(row["name"] == "deleted_at" for row in columns):
        return
    connection.execute("ALTER TABLE directories ADD COLUMN deleted_at TEXT NULL")


def _migrate_board_scoped_snips(connection: DBConnection) -> None:
    """把含 board_id 的旧 Snip/Item 表原子重建为全局 Snip 结构。"""

    columns = connection.execute("PRAGMA table_info(snips)").fetchall()
    if not columns or not any(row["name"] == "board_id" for row in columns):
        return

    duplicate = connection.execute(
        """
        SELECT object_key, COUNT(*) AS count
          FROM snips
         WHERE status <> 'DELETE'
         GROUP BY object_key
        HAVING COUNT(*) > 1
         LIMIT 1
        """
    ).fetchone()
    if duplicate is not None:
        raise RuntimeError(
            "旧 Snip 数据存在重复的非 DELETE object_key："
            f"{duplicate['object_key']}"
        )

    item_columns = connection.execute("PRAGMA table_info(items)").fetchall()
    connection.execute("PRAGMA foreign_keys = OFF")
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """
            CREATE TABLE snips__migration (
                snip_id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                source TEXT NOT NULL,
                finger_print TEXT NOT NULL,
                name TEXT NOT NULL,
                size INTEGER NOT NULL CHECK (size >= 0),
                object_key TEXT NOT NULL,
                status TEXT NOT NULL,
                update_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO snips__migration (
                snip_id, type, source, finger_print, name,
                size, object_key, status, update_at
            )
            SELECT snip_id, type, source, finger_print, name,
                   size, object_key,
                   CASE WHEN status = 'PENDING' THEN 'REVOKE' ELSE status END,
                   update_at
              FROM snips
            """
        )
        if item_columns:
            _rebuild_items_for_global_snips(connection)
        connection.execute("DROP TABLE snips")
        connection.execute("ALTER TABLE snips__migration RENAME TO snips")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.execute("PRAGMA foreign_keys = ON")


def _rebuild_items_for_global_snips(connection: DBConnection) -> None:
    """重建 Item 表，确保其外键明确指向迁移后的全局 Snip。"""

    connection.execute(
        """
        CREATE TABLE items__migration (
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
            updated_at TEXT NOT NULL,
            FOREIGN KEY (item_source_id) REFERENCES snips(snip_id),
            FOREIGN KEY (directory_id) REFERENCES directories(directory_id),
            FOREIGN KEY (board_id) REFERENCES boards(board_id) ON DELETE CASCADE
        )
        """
    )
    connection.execute(
        """
        INSERT INTO items__migration (
            item_id, item_name, item_source_type, item_source_id,
            directory_id, board_id, creator_id, status, revision,
            extra_params, created_at, updated_at
        )
        SELECT item_id, item_name, item_source_type, item_source_id,
               directory_id, board_id, creator_id, status, revision,
               extra_params, created_at, updated_at
          FROM items
        """
    )
    connection.execute("DROP TABLE items")
    connection.execute("ALTER TABLE items__migration RENAME TO items")


def _assert_foreign_keys(connection: DBConnection) -> None:
    """初始化结束后拒绝任何悬空外键，避免静默带病启动。"""

    violation = connection.execute("PRAGMA foreign_key_check").fetchone()
    if violation is not None:
        raise RuntimeError(
            "SQLite 外键检查失败："
            f"table={violation[0]}, rowid={violation[1]}"
        )
