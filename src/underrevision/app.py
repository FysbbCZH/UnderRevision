"""FastAPI 应用装配。"""

from __future__ import annotations

import logging

from fastapi import FastAPI

from underrevision.api.errors import register_common_error_handlers
from underrevision.api.trace import register_trace_middleware
from underrevision.auth.mock import DEV_USER
from underrevision.board.api.errors import register_board_error_handlers
from underrevision.board.api.routes import router as board_router
from underrevision.board.persistence.sqlite.schema import initialize_board_schema
from underrevision.board.persistence.sqlite.unit_of_work import SQLiteUnitOfWork
from underrevision.board.service import BoardService
from underrevision.config import AppConfig, load_config
from underrevision.database.sqlite import SQLiteDB
from underrevision.observability.json_logger import JsonEventLogger
from underrevision.observability.ports import EventLogger


LOGGER = logging.getLogger(__name__)


def create_app(
    config: AppConfig | None = None,
    event_logger: EventLogger | None = None,
) -> FastAPI:
    """加载依赖、初始化 schema 并创建 FastAPI 应用。"""

    resolved_config = config or load_config()
    resolved_config.prepare_directories()
    database = SQLiteDB(resolved_config.database_path)
    initialize_board_schema(database)
    resolved_event_logger = event_logger or JsonEventLogger.to_stdout()
    service = BoardService(
        lambda: SQLiteUnitOfWork(
            database,
            resolved_event_logger,
            DEV_USER.user_id,
        ),
        current_user=DEV_USER,
        event_logger=resolved_event_logger,
    )

    app = FastAPI(title="UnderRevision API", version="0.1.0")
    app.state.config = resolved_config
    app.state.database = database
    app.state.board_service = service
    app.state.current_user = DEV_USER
    app.state.event_logger = resolved_event_logger
    register_trace_middleware(app)
    register_common_error_handlers(app)
    register_board_error_handlers(app)
    app.include_router(board_router)

    LOGGER.info(
        "应用配置完成：mode=%s, db_provider=%s",
        resolved_config.running_mode,
        resolved_config.database_provider,
    )
    return app
