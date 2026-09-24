"""使用标准库 AST 固化源码模块依赖边界。"""

from __future__ import annotations

import ast
from pathlib import Path


SRC_ROOT = Path(__file__).resolve().parents[1] / "src"
PACKAGE_ROOT = SRC_ROOT / "underrevision"
BUSINESS_MODULES = {"board", "file", "knowledge"}


def test_source_imports_respect_module_boundaries() -> None:
    """所有源码 import 都必须遵守 Plan 规定的单向依赖。"""

    violations: list[str] = []
    for source_file in sorted(PACKAGE_ROOT.rglob("*.py")):
        relative = source_file.relative_to(PACKAGE_ROOT)
        modules = _imported_modules(source_file)
        for line_number, module in modules:
            reason = _boundary_violation(relative, module)
            if reason is not None:
                violations.append(
                    f"{relative}:{line_number} import {module}: {reason}"
                )

    assert violations == [], "发现越界依赖：\n" + "\n".join(violations)


def test_board_delete_does_not_manage_global_snips() -> None:
    """Board service/repository 不得重新引入全局 Snip 查询或 SQL 级联。"""

    service_tree = ast.parse(
        (PACKAGE_ROOT / "board/service.py").read_text(encoding="utf-8")
    )
    snip_attributes = [
        node.lineno
        for node in ast.walk(service_tree)
        if isinstance(node, ast.Attribute) and node.attr == "snips"
    ]
    assert snip_attributes == []

    repository_tree = ast.parse(
        (PACKAGE_ROOT / "board/persistence/sqlite/repository.py").read_text(
            encoding="utf-8"
        )
    )
    snip_sql = [
        node.value
        for node in ast.walk(repository_tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and "snips" in node.value.lower()
    ]
    assert snip_sql == []


def test_item_composition_uses_internal_file_port_without_public_file_router() -> None:
    """Item 应通过内部端口组合文件能力，应用不得保留独立文件路由。"""

    item_service = PACKAGE_ROOT / "board/item/service.py"
    imported = {module for _, module in _imported_modules(item_service)}
    assert "underrevision.board.item.ports.file" in imported
    assert "underrevision.board.file.service" not in imported
    assert not (PACKAGE_ROOT / "board/file/api/routes.py").exists()


def _imported_modules(source_file: Path) -> list[tuple[int, str]]:
    """解析文件中的绝对和相对 import，返回行号与完整模块名。"""

    tree = ast.parse(source_file.read_text(encoding="utf-8"), filename=str(source_file))
    package_parts = list(source_file.parent.relative_to(SRC_ROOT).parts)
    imports: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.extend((node.lineno, alias.name) for alias in node.names)
            continue
        if not isinstance(node, ast.ImportFrom):
            continue

        if node.level == 0:
            module = node.module or ""
        else:
            # level=1 表示当前包；每增加一级再向父包回退一层。
            kept_parts = max(0, len(package_parts) - node.level + 1)
            base = package_parts[:kept_parts]
            module = ".".join([*base, *(node.module or "").split(".")]).rstrip(".")
        imports.append((node.lineno, module))
    return imports


def _boundary_violation(relative: Path, module: str) -> str | None:
    """返回 import 违反的边界说明；合法依赖返回 None。"""

    parts = relative.parts
    if parts[0] == "models" and _matches(
        module,
        {
            "fastapi",
            "sqlite3",
            "underrevision.api",
            "underrevision.board",
            "underrevision.database",
            "underrevision.persistence",
        },
    ):
        return "领域模型不得依赖接口、业务实现或基础设施"

    is_board_port = parts[0] == "board" and "ports" in parts[1:-1]
    if is_board_port and _matches(
        module,
        {
            "fastapi",
            "sqlite3",
            "underrevision.board.api",
            "underrevision.board.directory.api",
            "underrevision.board.directory.persistence",
            "underrevision.board.directory.service",
            "underrevision.board.persistence",
            "underrevision.board.service",
            "underrevision.database",
        },
    ):
        return "Board 端口不得反向依赖 service、API 或具体实现"

    is_board_service = parts[0] == "board" and parts[-1] == "service.py"
    if is_board_service and _matches(
        module,
        {
            "fastapi",
            "sqlite3",
            "underrevision.board.api",
            "underrevision.board.directory.api",
            "underrevision.board.directory.persistence",
            "underrevision.board.persistence",
            "underrevision.database",
        },
    ):
        return "Board service 只能依赖模型、端口、领域错误和日志端口"

    if parts[0] == "persistence" and _matches(
        module,
        {
            "fastapi",
            "sqlite3",
            "underrevision.board",
            "underrevision.database",
        },
    ):
        return "公共 persistence 不得依赖业务模块或具体 provider"

    if parts[0] == "database" and _matches(
        module,
        {
            "underrevision.board",
            "underrevision.file",
            "underrevision.knowledge",
        },
    ):
        return "数据库 provider 不得反向依赖业务模块"

    if parts[0] in BUSINESS_MODULES:
        for other_module in BUSINESS_MODULES - {parts[0]}:
            if _matches(module, {f"underrevision.{other_module}.persistence"}):
                return "业务模块不得导入其他模块的具体 persistence"
        if _matches(module, {"underrevision.observability.json_logger"}):
            return "业务模块只能依赖事件端口与 trace 上下文"

    if _matches(module, {"underrevision.database.sqlite"}) and relative != Path(
        "app.py"
    ):
        return "只有 app.py 可以选择具体数据库 provider"

    if _matches(
        module,
        {
            "underrevision.board.persistence.sqlite",
            "underrevision.board.directory.persistence.sqlite",
        },
    ):
        inside_adapter = parts[:3] == (
            "board",
            "persistence",
            "sqlite",
        ) or parts[:4] == (
            "board",
            "directory",
            "persistence",
            "sqlite",
        )
        if relative != Path("app.py") and not inside_adapter:
            return "只有 app.py 或适配器内部可以绑定 Board SQLite 实现"

    return None


def _matches(module: str, prefixes: set[str]) -> bool:
    """判断模块是否等于或位于任一禁止前缀下。"""

    return any(module == prefix or module.startswith(f"{prefix}.") for prefix in prefixes)
