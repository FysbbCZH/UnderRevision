# Task 批次：Board Directory 管理

- 创建时间：2026-09-22T20:36:16+08:00
- Plan：.agents/plans/plan.md
- Plan 内容 SHA-256：5c9797714df3f1b56ecc5b99e1a7e95c8134d6e5491ad660380bd654a236f7f6
- Spec 基线复核：passed
- 基线复核时间：2026-09-22T20:35:11+08:00
- 当前有效批次：是

## T001 — 对齐目录模型、配置与根目录不变量

- 执行状态：done
- 任务目标：对齐 Directory 模型字段、深度配置、根目录名称与透明 API
- 任务来源：Plan 步骤 2；现有模型字段和根目录名称不符合当前 Spec
- 涉及的文件：
  - config.yaml
  - src/underrevision/config.py
  - src/underrevision/models/board/__init__.py
  - src/underrevision/models/board/board.py
  - src/underrevision/models/board/directory.py
  - src/underrevision/board/service.py
  - src/underrevision/board/ports/repository.py
  - src/underrevision/board/persistence/sqlite/repository.py
  - src/underrevision/board/persistence/sqlite/schema.py
  - src/underrevision/board/api/schemas.py
  - tests/conftest.py
  - tests/test_config.py
  - tests/board/test_service.py
  - tests/board/persistence/sqlite/test_repository.py
  - tests/board/api/test_routes.py

## T002 — 建立目录持久化端口与共享事务

- 执行状态：done
- 任务目标：实现 Directory Repository 并接入 Board SQLite Unit of Work
- 任务来源：Plan 步骤 3；现有 Unit of Work 只暴露 Board Repository
- 涉及的文件：
  - src/underrevision/board/directory/__init__.py
  - src/underrevision/board/directory/errors.py
  - src/underrevision/board/directory/ports/__init__.py
  - src/underrevision/board/directory/ports/repository.py
  - src/underrevision/board/directory/persistence/__init__.py
  - src/underrevision/board/directory/persistence/sqlite/__init__.py
  - src/underrevision/board/directory/persistence/sqlite/repository.py
  - src/underrevision/board/ports/unit_of_work.py
  - src/underrevision/board/persistence/sqlite/unit_of_work.py
  - tests/board/directory/__init__.py
  - tests/board/directory/persistence/__init__.py
  - tests/board/directory/persistence/sqlite/__init__.py
  - tests/board/directory/persistence/sqlite/test_repository.py

## T003 — 实现目录领域服务与业务不变量

- 执行状态：done
- 任务目标：实现目录 CRUD、树构建、同级唯一、防环与深度限制
- 任务来源：Plan 步骤 4；Directory Spec 已明确完整领域规则
- 涉及的文件：
  - src/underrevision/board/directory/service.py
  - src/underrevision/models/board/directory.py
  - tests/board/directory/test_service.py

## T004 — 接入目录 HTTP API 与事件日志

- 执行状态：done
- 任务目标：实现五个 Directory 端点、错误合同、装配和链路日志
- 任务来源：Plan 步骤 5；用户授权按已审核 Plan 自主设计 API
- 涉及的文件：
  - src/underrevision/board/directory/api/__init__.py
  - src/underrevision/board/directory/api/routes.py
  - src/underrevision/board/directory/api/schemas.py
  - src/underrevision/board/directory/api/errors.py
  - src/underrevision/board/directory/service.py
  - src/underrevision/models/board/directory.py
  - src/underrevision/app.py
  - tests/conftest.py
  - tests/board/api/test_routes.py
  - tests/board/directory/api/__init__.py
  - tests/board/directory/api/test_routes.py

## T005 — 固化架构边界并完成全量回归

- 执行状态：done
- 任务目标：覆盖 Directory 子模块依赖边界并执行全部最终验收
- 任务来源：Plan 步骤 6；新增垂直子模块必须保持单向依赖
- 涉及的文件：
  - tests/test_architecture.py
