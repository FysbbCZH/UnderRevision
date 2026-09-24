"""配置加载规则测试。"""

from pathlib import Path

import pytest

from underrevision.config import ConfigError, load_config


def _write_config(
    path: Path,
    sqlite_path: str = "app.db",
    provider: str = "sqlite",
    max_directory_depth: object | None = None,
    object_storage_path: object | None = None,
    snip_grace_period: object | None = None,
    max_text_size: object | None = None,
) -> None:
    """写入测试使用的最小 YAML 配置。"""

    lines = [
        "db_config:",
        f"  provider: {provider}",
        "  sqlite:",
        f"    path: {sqlite_path}",
    ]
    if max_directory_depth is not None:
        lines.extend(
            [
                "board_config:",
                f"  max_directory_depth: {str(max_directory_depth).lower()}",
            ]
        )
    if object_storage_path is not None:
        lines.extend(
            [
                "objectStorage_config:",
                "  provider: local",
                "  local:",
                f"    path: {object_storage_path}",
            ]
        )
    if snip_grace_period is not None:
        lines.extend(
            [
                "object_config:",
                "  grace_period:",
                f"    snip: {str(snip_grace_period).lower()}",
            ]
        )
    if max_text_size is not None:
        lines.extend(
            [
                "file_config:",
                f"  max_text_size_bytes: {str(max_text_size).lower()}",
            ]
        )
    path.write_text(
        "\n".join([*lines, ""]),
        encoding="utf-8",
    )


def test_load_config_uses_local_defaults(tmp_path: Path) -> None:
    """默认 local 模式应将数据库放在项目 .data 目录。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path)

    config = load_config(config_path=config_path, environ={}, project_root=tmp_path)

    assert config.running_mode == "local"
    assert config.database_provider == "sqlite"
    assert config.data_root == tmp_path / ".data"
    assert config.database_path == tmp_path / ".data" / "app.db"
    assert config.max_directory_depth == 20
    assert config.object_storage_provider == "local"
    assert config.object_storage_path == tmp_path / ".data" / "objects"
    assert config.snip_grace_period_seconds == 30
    assert config.max_text_file_size_bytes == 20 * 1024 * 1024


def test_load_config_reads_directory_depth(tmp_path: Path) -> None:
    """显式目录深度应覆盖默认值。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path, max_directory_depth=8)

    config = load_config(config_path=config_path, environ={}, project_root=tmp_path)

    assert config.max_directory_depth == 8


@pytest.mark.parametrize("value", [0, -1, True, "deep"])
def test_invalid_directory_depth_fails(tmp_path: Path, value: object) -> None:
    """目录深度必须是大于等于 1 的非布尔整数。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path, max_directory_depth=value)

    with pytest.raises(ConfigError, match="max_directory_depth"):
        load_config(config_path=config_path, environ={}, project_root=tmp_path)


def test_local_mode_falls_back_to_sqlite(tmp_path: Path) -> None:
    """local 模式必须忽略其他 provider 并回退到 SQLite。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path, provider="remote-db")

    config = load_config(config_path=config_path, environ={}, project_root=tmp_path)

    assert config.database_provider == "sqlite"


def test_relative_data_root_is_based_on_project_root(tmp_path: Path) -> None:
    """相对 DATA_ROOT 应以项目根目录为基准解析。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path, sqlite_path="db/main.db")

    config = load_config(
        config_path=config_path,
        environ={"DATA_ROOT": "runtime-data"},
        project_root=tmp_path,
    )

    assert config.database_path == tmp_path / "runtime-data" / "db" / "main.db"


@pytest.mark.parametrize("running_mode", ["", "production", "LOCAL"])
def test_unsupported_running_mode_fails(tmp_path: Path, running_mode: str) -> None:
    """当前仅接受精确的 local 运行模式。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path)

    with pytest.raises(ConfigError, match="运行模式"):
        load_config(
            config_path=config_path,
            environ={"RUNNING_MODE": running_mode},
            project_root=tmp_path,
        )


@pytest.mark.parametrize("sqlite_path", ["/tmp/outside.db", "../outside.db", "."])
def test_sqlite_path_must_stay_inside_data_root(
    tmp_path: Path, sqlite_path: str
) -> None:
    """SQLite 路径不得使用绝对地址或逃逸 DATA_ROOT。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path, sqlite_path=sqlite_path)

    with pytest.raises(ConfigError):
        load_config(config_path=config_path, environ={}, project_root=tmp_path)


def test_missing_config_file_fails(tmp_path: Path) -> None:
    """缺失配置文件时必须快速失败。"""

    with pytest.raises(ConfigError, match="配置文件不存在"):
        load_config(
            config_path=tmp_path / "missing.yaml",
            environ={},
            project_root=tmp_path,
        )


def test_prepare_directories_creates_database_parent(tmp_path: Path) -> None:
    """准备运行目录时应创建数据库父目录。"""

    config_path = tmp_path / "config.yaml"
    _write_config(config_path, sqlite_path="db/main.db")
    config = load_config(config_path=config_path, environ={}, project_root=tmp_path)

    config.prepare_directories()

    assert config.database_path.parent.is_dir()
    assert config.resolved_object_storage_path.is_dir()


def test_load_config_reads_file_storage_settings(tmp_path: Path) -> None:
    """对象目录、宽限期和文件上限应从配置读取并限定在 DATA_ROOT。"""

    config_path = tmp_path / "config.yaml"
    _write_config(
        config_path,
        object_storage_path="blob/files",
        snip_grace_period=45,
        max_text_size=4096,
    )

    config = load_config(config_path=config_path, environ={}, project_root=tmp_path)

    assert config.object_storage_path == tmp_path / ".data" / "blob" / "files"
    assert config.snip_grace_period_seconds == 45
    assert config.max_text_file_size_bytes == 4096


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("object_storage_path", "../outside"),
        ("snip_grace_period", 0),
        ("snip_grace_period", True),
        ("max_text_size", -1),
        ("max_text_size", "large"),
    ],
)
def test_invalid_file_storage_settings_fail(
    tmp_path: Path,
    field: str,
    value: object,
) -> None:
    """文件存储相关配置非法时必须快速失败。"""

    config_path = tmp_path / "config.yaml"
    arguments = {field: value}
    _write_config(config_path, **arguments)

    with pytest.raises(ConfigError):
        load_config(config_path=config_path, environ={}, project_root=tmp_path)
