# Task 批次：Board CRUD 后端

- 创建时间：2026-09-22T12:38:37+08:00
- Plan：.agents/plans/plan.md
- Plan SHA-256：8c09569faa6f68543fbc03de23cacb9ed2c555e03f88518e94b23dafaf723801
- Spec 基线复核：passed
- 基线复核时间：2026-09-22T12:37:31+08:00
- 当前有效批次：是

## T001 — 配置与工程骨架

- 执行状态：done
- 任务目标：建立依赖、YAML 配置加载、环境变量规则和固定用户
- 任务来源：Plan 第 4.4、6、7、8 节；当前仅有 Hello World
- 涉及的文件：
  - pyproject.toml
  - uv.lock
  - config.yaml
  - src/underrevision/__init__.py
  - src/underrevision/config.py
  - src/underrevision/auth.py
  - tests/__init__.py
  - tests/test_config.py

## T002 — SQLite 与 Repository

- 执行状态：done
- 任务目标：实现 Board/根目录模型、事务、schema 和持久化 CRUD
- 任务来源：Plan 第 4、7、8 节；当前没有领域和持久化实现
- 涉及的文件：
  - src/underrevision/board/__init__.py
  - src/underrevision/board/models.py
  - src/underrevision/board/errors.py
  - src/underrevision/persistence/__init__.py
  - src/underrevision/persistence/db.py
  - src/underrevision/persistence/repository.py
  - tests/test_repository.py

## T003 — Board 业务服务

- 执行状态：done
- 任务目标：实现创建、列表、详情、改名和空 Board 删除编排
- 任务来源：Plan 第 2、4.3、6、8 节；业务规则不得进入 Repository
- 涉及的文件：
  - src/underrevision/board/service.py
  - tests/test_board_service.py

## T004 — HTTP API 与验收

- 执行状态：done
- 任务目标：实现五个 HTTP 端点、错误映射、启动入口和完整验收
- 任务来源：Plan 第 5、8、9 节；当前没有 Web API
- 批次调整：加入 `.gitignore`，排除测试和编译产生的 Python 缓存
- 涉及的文件：
  - .gitignore
  - src/underrevision/api/__init__.py
  - src/underrevision/api/schemas.py
  - src/underrevision/api/routes.py
  - src/underrevision/api/errors.py
  - src/underrevision/app.py
  - src/main.py
  - tests/conftest.py
  - tests/test_board_api.py
  - README.md
