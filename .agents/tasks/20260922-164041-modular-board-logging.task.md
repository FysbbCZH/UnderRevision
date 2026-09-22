# Task 批次：Board 模块化与事件日志

- 创建时间：2026-09-22T16:40:41+08:00
- Plan：.agents/plans/plan.md
- Plan 内容 SHA-256：633d74c5a49dc1b3e5025d87b3c9f639574ae246097d94a05984a8d74462d910
- Spec 基线复核：passed
- 基线复核时间：2026-09-22T16:40:41+08:00
- 当前有效批次：是

## T001 — 建立领域模型与 Board 端口

- 执行状态：done
- 任务目标：归位领域模型和 mock 身份，并让 Board service 只依赖端口
- 任务来源：Plan 步骤 1、2 与当前模型、身份及 UoW 接口散落事实
- 涉及的文件：
  - src/underrevision/models/__init__.py
  - src/underrevision/models/auth.py
  - src/underrevision/models/board/__init__.py
  - src/underrevision/models/board/board.py
  - src/underrevision/auth.py
  - src/underrevision/auth/__init__.py
  - src/underrevision/auth/mock.py
  - src/underrevision/board/models.py
  - src/underrevision/board/ports/__init__.py
  - src/underrevision/board/ports/repository.py
  - src/underrevision/board/ports/unit_of_work.py
  - src/underrevision/board/service.py
  - src/underrevision/api/schemas.py
  - src/underrevision/persistence/repository.py
  - tests/test_repository.py

## T002 — 拆分数据库与 SQLite 适配器

- 执行状态：done
- 任务目标：公共 persistence 仅留数据库契约，Board SQLite 实现归入业务模块
- 任务来源：Plan 步骤 3 与当前 DB、DDL、Repository、UoW 混合事实
- 涉及的文件：
  - src/underrevision/persistence/__init__.py
  - src/underrevision/persistence/db.py
  - src/underrevision/persistence/repository.py
  - src/underrevision/database/__init__.py
  - src/underrevision/database/sqlite.py
  - src/underrevision/board/persistence/__init__.py
  - src/underrevision/board/persistence/sqlite/__init__.py
  - src/underrevision/board/persistence/sqlite/schema.py
  - src/underrevision/board/persistence/sqlite/repository.py
  - src/underrevision/board/persistence/sqlite/unit_of_work.py
  - src/underrevision/app.py

## T003 — 收拢 Board HTTP 接口

- 执行状态：done
- 任务目标：迁移 Board 路由、DTO 和领域错误映射并保持 HTTP 合同不变
- 任务来源：Plan 步骤 4 与当前 Board HTTP 代码位于公共 API 包的事实
- 涉及的文件：
  - src/underrevision/api/errors.py
  - src/underrevision/api/routes.py
  - src/underrevision/api/schemas.py
  - src/underrevision/board/api/__init__.py
  - src/underrevision/board/api/errors.py
  - src/underrevision/board/api/routes.py
  - src/underrevision/board/api/schemas.py
  - src/underrevision/app.py

## T004 — 接入 trace 与结构化事件日志

- 执行状态：done
- 任务目标：实现可注入的 JSON 事件日志并覆盖 Board CRUD 关键边界
- 任务来源：Plan 步骤 5 与根 Spec 的 trace、事件字段及失败降级要求
- 涉及的文件：
  - src/underrevision/api/errors.py
  - src/underrevision/api/trace.py
  - src/underrevision/board/api/errors.py
  - src/underrevision/board/errors.py
  - src/underrevision/board/service.py
  - src/underrevision/board/persistence/sqlite/repository.py
  - src/underrevision/board/persistence/sqlite/unit_of_work.py
  - src/underrevision/observability/__init__.py
  - src/underrevision/observability/context.py
  - src/underrevision/observability/ports.py
  - src/underrevision/observability/json_logger.py
  - src/underrevision/app.py
  - tests/conftest.py
  - tests/test_board_api.py
  - tests/test_board_service.py
  - tests/test_observability.py
  - tests/test_repository.py

## T005 — 重排测试并建立架构门禁

- 执行状态：done
- 任务目标：测试目录对齐源码所有权并自动阻止越界依赖
- 任务来源：Plan 步骤 6、7 与当前测试平铺且没有架构边界检查的事实
- 涉及的文件：
  - tests/conftest.py
  - tests/test_board_api.py
  - tests/test_board_service.py
  - tests/test_repository.py
  - tests/board/__init__.py
  - tests/board/api/__init__.py
  - tests/board/api/test_routes.py
  - tests/board/test_service.py
  - tests/board/persistence/__init__.py
  - tests/board/persistence/sqlite/__init__.py
  - tests/board/persistence/sqlite/test_repository.py
  - tests/test_architecture.py
  - tests/test_observability.py
  - src/underrevision/app.py
  - src/underrevision/observability/json_logger.py
