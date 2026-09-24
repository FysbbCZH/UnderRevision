# Task 批次：全局 Snip 与孤儿扫描

- 创建时间：2026-09-25T02:47:38+08:00
- Plan：.agents/plans/plan.md
- Plan 内容 SHA-256：020cebcdf7c7edc8dd8d9279dba85cf61403d6cc41269647cd192512ed3ca530
- 关联 Plan：.agents/plans/board/item/plan.md
- 关联 Plan 内容 SHA-256：8ace4e5b508a8881514ff9fff76f8898bab3c8574bb41be121746caf5de24805
- 关联 Plan：.agents/plans/board/file/plan.md
- 关联 Plan 内容 SHA-256：449c6acdb7d80d5f77c91c6d86677fbc98e055aa9fee95b21f39b05b215e1ba8
- 关联 Plan：.agents/plans/board/plan.md
- 关联 Plan 内容 SHA-256：e4dcd16073fc95a4874758a023b5853f6c31842b6634fafbc435a925661b32a0
- Spec 基线复核：passed
- 基线复核时间：2026-09-25T02:47:38+08:00
- 当前有效批次：是

## T001 — 重构全局 Snip 持久化

- 执行状态：done
- 任务目标：移除 Snip 的 Board 归属并完成可回退的 SQLite 迁移
- 任务来源：Item Plan 要求全局 Snip、条件迁移与旧库兼容
- 涉及的文件：
  - src/underrevision/models/board/snip.py
  - src/underrevision/board/file/ports/repository.py
  - src/underrevision/board/file/ports/unit_of_work.py
  - src/underrevision/board/file/persistence/sqlite/repository.py
  - src/underrevision/board/persistence/sqlite/schema.py
  - src/underrevision/board/persistence/sqlite/unit_of_work.py
  - src/underrevision/board/ports/unit_of_work.py
  - tests/board/file/persistence/sqlite/test_repository.py
  - tests/board/persistence/sqlite/test_schema.py

## T002 — 扩展原子对象存储

- 执行状态：done
- 任务目标：提供不覆盖提交、受限枚举和安全流式读取能力
- 任务来源：File Plan 要求并发首胜和 snip/files 孤儿枚举
- 涉及的文件：
  - src/underrevision/board/file/ports/object_storage.py
  - src/underrevision/board/file/persistence/local/object_storage.py
  - tests/board/file/test_local_storage.py

## T003 — 实现单请求文件上传

- 执行状态：done
- 任务目标：以对象优先方式完成上传、复用、恢复和受控下载
- 任务来源：File Plan 废弃 prepare/PENDING/PUT 并要求事务收敛
- 涉及的文件：
  - src/underrevision/board/file/service.py
  - src/underrevision/board/file/errors.py
  - src/underrevision/board/file/api/routes.py
  - src/underrevision/board/file/api/schemas.py
  - src/underrevision/board/file/api/errors.py
  - tests/board/file/test_service.py
  - tests/board/file/api/test_routes.py

## T004 — 实现孤儿扫描与统一清理

- 执行状态：done
- 任务目标：扫描孤儿对象、补建 REVOKE 并幂等推进生命周期
- 任务来源：File Spec 新增孤儿实体延迟处理和宽限期要求
- 涉及的文件：
  - src/underrevision/board/file/cleaner.py
  - src/underrevision/app.py
  - tests/board/file/test_cleaner.py

## T005 — 对齐 Item 全局引用事务

- 执行状态：done
- 任务目标：按全局 ACTIVE Snip 创建 Item 并保持 CRUD 与墓碑语义
- 任务来源：Item Plan 要求 Snip 检查与 Item 创建处于同一事务
- 涉及的文件：
  - src/underrevision/board/item/service.py
  - src/underrevision/board/item/query_service.py
  - src/underrevision/board/item/persistence/sqlite/repository.py
  - src/underrevision/board/item/api/routes.py
  - src/underrevision/board/item/api/schemas.py
  - tests/board/item/test_service.py
  - tests/board/item/test_query_service.py
  - tests/board/item/persistence/sqlite/test_repository.py
  - tests/board/item/api/test_routes.py

## T006 — 解耦 Board 与物理 Snip

- 执行状态：done
- 任务目标：删除 Board/Directory 时只处理逻辑资源和墓碑
- 任务来源：Board Plan 禁止 Board 删除门禁或级联操作全局 Snip
- 涉及的文件：
  - src/underrevision/board/service.py
  - src/underrevision/board/persistence/sqlite/repository.py
  - src/underrevision/board/directory/service.py
  - src/underrevision/board/directory/persistence/sqlite/repository.py
  - tests/board/test_service.py
  - tests/board/persistence/sqlite/test_repository.py
  - tests/board/directory/test_service.py

## T007 — 完成跨模块验收

- 执行状态：done
- 任务目标：验证架构边界、OpenAPI 合同、迁移与全链路最终一致性
- 任务来源：协调 Plan 要求完整测试、基线复核和差异检查
- 涉及的文件：
  - tests/test_architecture.py
  - tests/conftest.py
  - tests/test_config.py
  - tests/board/file/api/test_routes.py
  - tests/board/item/api/test_routes.py
  - tests/board/test_service.py
