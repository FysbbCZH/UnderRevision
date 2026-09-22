"""FastAPI 应用装配。"""

from __future__ import annotations

import logging

from fastapi import FastAPI

from underrevision.api.errors import register_error_handlers
from underrevision.api.routes import router as board_router
from underrevision.board.service import BoardService
from underrevision.config import AppConfig, load_config
from underrevision.persistence.db import SQLiteDB
from underrevision.persistence.repository import SQLiteUnitOfWork


LOGGER = logging.getLogger(__name__)


def create_app(config: AppConfig | None = None) -> FastAPI:
    """加载依赖、初始化 schema 并创建 FastAPI 应用。"""

    resolved_config = config or load_config()
    resolved_config.prepare_directories()
    database = SQLiteDB(resolved_config.database_path)
    database.initialize_schema()
    service = BoardService(lambda: SQLiteUnitOfWork(database))

    app = FastAPI(title="UnderRevision API", version="0.1.0")
    app.state.config = resolved_config
    app.state.database = database
    app.state.board_service = service
    register_error_handlers(app)
    app.include_router(board_router)

    LOGGER.info(
        "应用配置完成：mode=%s, db_provider=%s, db_path=%s",
        resolved_config.running_mode,
        resolved_config.database_provider,
        resolved_config.database_path,
    )
    return app

