"""应用配置加载与本地数据路径校验。"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


DEFAULT_RUNNING_MODE = "local"
DEFAULT_CONFIG_FILE = "config.yaml"
DEFAULT_DATA_DIRECTORY = ".data"
DEFAULT_MAX_DIRECTORY_DEPTH = 20
DEFAULT_OBJECT_STORAGE_DIRECTORY = "objects"
DEFAULT_SNIP_GRACE_PERIOD_SECONDS = 30
DEFAULT_MAX_TEXT_FILE_SIZE_BYTES = 20 * 1024 * 1024


class ConfigError(ValueError):
    """表示配置缺失、类型错误或违反路径安全约束。"""


@dataclass(frozen=True, slots=True)
class AppConfig:
    """应用启动后使用的、已经校验并解析完成的配置。"""

    running_mode: str
    data_root: Path
    database_provider: str
    database_path: Path
    max_directory_depth: int = DEFAULT_MAX_DIRECTORY_DEPTH
    object_storage_provider: str = "local"
    object_storage_path: Path | None = None
    snip_grace_period_seconds: int = DEFAULT_SNIP_GRACE_PERIOD_SECONDS
    max_text_file_size_bytes: int = DEFAULT_MAX_TEXT_FILE_SIZE_BYTES

    @property
    def resolved_object_storage_path(self) -> Path:
        """返回本地对象存储根目录，并兼容测试中的最小配置构造。"""

        return self.object_storage_path or (self.data_root / DEFAULT_OBJECT_STORAGE_DIRECTORY)

    def prepare_directories(self) -> None:
        """创建数据根目录、数据库父目录和本地对象存储目录。"""

        self.data_root.mkdir(parents=True, exist_ok=True)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.resolved_object_storage_path.mkdir(parents=True, exist_ok=True)


def load_config(
    config_path: Path | None = None,
    environ: Mapping[str, str] | None = None,
    project_root: Path | None = None,
) -> AppConfig:
    """读取环境变量和 YAML，返回经过完整校验的应用配置。"""

    resolved_project_root = (project_root or _default_project_root()).resolve()
    source_environ = os.environ if environ is None else environ
    running_mode = source_environ.get("RUNNING_MODE", DEFAULT_RUNNING_MODE).strip()
    if running_mode != DEFAULT_RUNNING_MODE:
        raise ConfigError(f"当前不支持运行模式：{running_mode or '<empty>'}")

    data_root = _resolve_data_root(source_environ, resolved_project_root)
    yaml_path = (config_path or resolved_project_root / DEFAULT_CONFIG_FILE).resolve()
    raw_config = _load_yaml(yaml_path)
    sqlite_relative_path = _read_sqlite_path(raw_config)
    max_directory_depth = _read_max_directory_depth(raw_config)
    object_storage_relative_path = _read_object_storage_path(raw_config)
    snip_grace_period_seconds = _read_positive_integer(
        raw_config,
        section_path=("object_config", "grace_period"),
        field_name="snip",
        default=DEFAULT_SNIP_GRACE_PERIOD_SECONDS,
    )
    max_text_file_size_bytes = _read_positive_integer(
        raw_config,
        section_path=("file_config",),
        field_name="max_text_size_bytes",
        default=DEFAULT_MAX_TEXT_FILE_SIZE_BYTES,
    )
    database_path = _resolve_child_path(
        data_root,
        sqlite_relative_path,
        field_name="db_config.sqlite.path",
    )
    object_storage_path = _resolve_child_path(
        data_root,
        object_storage_relative_path,
        field_name="objectStorage_config.local.path",
    )

    # 规范要求 local 模式直接回退到 SQLite，不受 provider 配置值影响。
    return AppConfig(
        running_mode=running_mode,
        data_root=data_root,
        database_provider="sqlite",
        database_path=database_path,
        max_directory_depth=max_directory_depth,
        object_storage_provider="local",
        object_storage_path=object_storage_path,
        snip_grace_period_seconds=snip_grace_period_seconds,
        max_text_file_size_bytes=max_text_file_size_bytes,
    )


def _default_project_root() -> Path:
    """根据当前包位置确定项目根目录。"""

    return Path(__file__).resolve().parents[2]


def _resolve_data_root(
    environ: Mapping[str, str], project_root: Path
) -> Path:
    """将 DATA_ROOT 解析为规范化绝对路径。"""

    configured = environ.get("DATA_ROOT", DEFAULT_DATA_DIRECTORY).strip()
    if not configured:
        raise ConfigError("DATA_ROOT 不能为空")

    path = Path(configured).expanduser()
    if not path.is_absolute():
        path = project_root / path
    return path.resolve()


def _load_yaml(path: Path) -> dict[str, Any]:
    """安全读取 YAML 根对象。"""

    if not path.is_file():
        raise ConfigError(f"配置文件不存在：{path}")
    try:
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, yaml.YAMLError) as error:
        raise ConfigError(f"无法读取配置文件：{path}") from error
    if not isinstance(loaded, dict):
        raise ConfigError("配置文件根节点必须是映射")
    return loaded


def _read_sqlite_path(config: Mapping[str, Any]) -> str:
    """从 db_config 中取得必填的 SQLite 相对路径。"""

    db_config = config.get("db_config")
    if not isinstance(db_config, Mapping):
        raise ConfigError("db_config 必须是映射")
    sqlite_config = db_config.get("sqlite")
    if not isinstance(sqlite_config, Mapping):
        raise ConfigError("db_config.sqlite 必须是映射")
    sqlite_path = sqlite_config.get("path")
    if not isinstance(sqlite_path, str) or not sqlite_path.strip():
        raise ConfigError("db_config.sqlite.path 必须是非空字符串")
    return sqlite_path.strip()


def _read_max_directory_depth(config: Mapping[str, Any]) -> int:
    """读取目录最大深度；配置缺省时使用规范规定的 20 层。"""

    board_config = config.get("board_config")
    if board_config is None:
        return DEFAULT_MAX_DIRECTORY_DEPTH
    if not isinstance(board_config, Mapping):
        raise ConfigError("board_config 必须是映射")

    value = board_config.get("max_directory_depth", DEFAULT_MAX_DIRECTORY_DEPTH)
    # bool 是 int 的子类，必须显式排除，避免 true 被解释为 1。
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ConfigError("board_config.max_directory_depth 必须是大于等于 1 的整数")
    return value


def _read_object_storage_path(config: Mapping[str, Any]) -> str:
    """读取本地对象存储相对路径；未配置时使用 objects。"""

    storage_config = config.get("objectStorage_config")
    if storage_config is None:
        return DEFAULT_OBJECT_STORAGE_DIRECTORY
    if not isinstance(storage_config, Mapping):
        raise ConfigError("objectStorage_config 必须是映射")
    local_config = storage_config.get("local")
    if local_config is None:
        return DEFAULT_OBJECT_STORAGE_DIRECTORY
    if not isinstance(local_config, Mapping):
        raise ConfigError("objectStorage_config.local 必须是映射")
    value = local_config.get("path", DEFAULT_OBJECT_STORAGE_DIRECTORY)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("objectStorage_config.local.path 必须是非空字符串")
    return value.strip()


def _read_positive_integer(
    config: Mapping[str, Any],
    section_path: tuple[str, ...],
    field_name: str,
    default: int,
) -> int:
    """读取可选的正整数配置，并显式拒绝布尔值。"""

    current: object = config
    for section_name in section_path:
        if not isinstance(current, Mapping):
            dotted = ".".join(section_path)
            raise ConfigError(f"{dotted} 必须是映射")
        current = current.get(section_name)
        if current is None:
            return default
    if not isinstance(current, Mapping):
        dotted = ".".join(section_path)
        raise ConfigError(f"{dotted} 必须是映射")
    value = current.get(field_name, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        dotted = ".".join((*section_path, field_name))
        raise ConfigError(f"{dotted} 必须是大于等于 1 的整数")
    return value


def _resolve_child_path(root: Path, value: str, field_name: str) -> Path:
    """解析必须位于指定根目录内的相对路径。"""

    relative_path = Path(value).expanduser()
    if relative_path.is_absolute():
        raise ConfigError(f"{field_name} 必须是相对路径")

    candidate = (root / relative_path).resolve()
    if candidate == root or not candidate.is_relative_to(root):
        raise ConfigError(f"{field_name} 不得逃逸 DATA_ROOT")
    return candidate
