"""FastAPI 应用装配。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from underrevision.api.errors import register_common_error_handlers
from underrevision.api.trace import register_trace_middleware
from underrevision.auth.mock import DEV_USER
from underrevision.board.api.errors import register_board_error_handlers
from underrevision.board.api.routes import router as board_router
from underrevision.board.directory.api.errors import register_directory_error_handlers
from underrevision.board.directory.api.routes import router as directory_router
from underrevision.board.directory.service import DirectoryService
from underrevision.board.file.api.errors import register_file_error_handlers
from underrevision.board.file.cleaner import SnipMaintenance
from underrevision.board.file.persistence.local.object_storage import LocalObjectStorage
from underrevision.board.file.service import FileService
from underrevision.board.item.api.errors import register_item_error_handlers
from underrevision.board.item.api.routes import router as item_router
from underrevision.board.item.query_service import ItemQueryService
from underrevision.board.item.service import ItemService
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

    def unit_of_work_factory() -> SQLiteUnitOfWork:
        """为每次业务操作创建独立的 SQLite 事务边界。"""

        return SQLiteUnitOfWork(
            database,
            resolved_event_logger,
            DEV_USER.user_id,
        )

    def immediate_unit_of_work_factory() -> SQLiteUnitOfWork:
        """创建会在进入时取得 SQLite 写锁的事务边界。"""

        return SQLiteUnitOfWork(
            database,
            resolved_event_logger,
            DEV_USER.user_id,
            transaction_mode="IMMEDIATE",
        )

    board_service = BoardService(
        unit_of_work_factory,
        current_user=DEV_USER,
        event_logger=resolved_event_logger,
        mutation_unit_of_work_factory=immediate_unit_of_work_factory,
    )
    directory_service = DirectoryService(
        unit_of_work_factory,
        max_directory_depth=resolved_config.max_directory_depth,
        current_user=DEV_USER,
        event_logger=resolved_event_logger,
        mutation_unit_of_work_factory=immediate_unit_of_work_factory,
    )
    object_storage = LocalObjectStorage(
        resolved_config.resolved_object_storage_path,
        resolved_event_logger,
        DEV_USER.user_id,
    )
    file_service = FileService(
        unit_of_work_factory,
        immediate_unit_of_work_factory,
        object_storage,
        resolved_config.max_text_file_size_bytes,
        current_user=DEV_USER,
        event_logger=resolved_event_logger,
    )
    item_service = ItemService(
        unit_of_work_factory,
        immediate_unit_of_work_factory,
        file_service,
        current_user=DEV_USER,
        event_logger=resolved_event_logger,
    )
    item_query_service = ItemQueryService(
        unit_of_work_factory,
        current_user=DEV_USER,
        event_logger=resolved_event_logger,
    )
    snip_maintenance = SnipMaintenance(
        unit_of_work_factory,
        immediate_unit_of_work_factory,
        object_storage,
        resolved_config.snip_grace_period_seconds,
        event_logger=resolved_event_logger,
        poll_interval_seconds=min(
            5.0,
            float(resolved_config.snip_grace_period_seconds),
        ),
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """随应用启停单进程 Snip 清理循环。"""

        maintenance_task = asyncio.create_task(
            snip_maintenance.run_forever(),
            name="underrevision-snip-maintenance",
        )
        application.state.snip_maintenance_task = maintenance_task
        try:
            yield
        finally:
            maintenance_task.cancel()
            with suppress(asyncio.CancelledError):
                await maintenance_task

    app = FastAPI(
        title="UnderRevision API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.config = resolved_config
    app.state.database = database
    app.state.board_service = board_service
    app.state.directory_service = directory_service
    app.state.file_service = file_service
    app.state.object_storage = object_storage
    app.state.item_service = item_service
    app.state.item_query_service = item_query_service
    app.state.snip_maintenance = snip_maintenance
    app.state.current_user = DEV_USER
    app.state.event_logger = resolved_event_logger
    register_trace_middleware(app)
    register_common_error_handlers(app)
    register_board_error_handlers(app)
    register_directory_error_handlers(app)
    register_file_error_handlers(app)
    register_item_error_handlers(app)
    app.include_router(board_router)
    app.include_router(directory_router)
    app.include_router(item_router)

    LOGGER.info(
        "应用配置完成：mode=%s, db_provider=%s",
        resolved_config.running_mode,
        resolved_config.database_provider,
    )
    return app
