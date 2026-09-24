# Task 批次：Item 包装文件能力

- 创建时间：2026-09-25T03:19:53+08:00
- Plan：.agents/plans/board/plan.md
- Plan 内容 SHA-256：57b5d1f409f6235883ba4ff38a93569a0d32fd76217804965d44f705c26debf2
- Spec 基线复核：passed
- 基线复核时间：2026-09-25T03:18:47+08:00
- 当前有效批次：否（Plan 已调整文件类型创建路径）

## T001 — 拆分文件准备与 Snip 收敛

- 执行状态：done
- 任务目标：让对象准备与最终 Snip 写入可由外部事务组合
- 任务来源：Plan 要求 Snip 与 Item 在同一个最终数据库事务提交
- 涉及的文件：
  - src/underrevision/board/file/models.py
  - src/underrevision/board/file/service.py
  - tests/board/file/test_service.py

## T002 — 实现本地文件 Item 组合创建

- 执行状态：done
- 任务目标：由 Item 应用层一次完成上传、Snip 收敛和 Item 创建
- 任务来源：Plan 要求所有公开文件能力包装为 Item 用例
- 涉及的文件：
  - src/underrevision/board/item/ports/file.py
  - src/underrevision/board/item/service.py
  - tests/board/item/test_service.py

## T003 — 收拢 multipart Item API

- 执行状态：done
- 任务目标：只保留 Item 路径下的创建、下载、查询和删除能力
- 任务来源：Plan 废弃独立 files 与 Snip 公开接口
- 涉及的文件：
  - pyproject.toml
  - uv.lock
  - src/underrevision/app.py
  - src/underrevision/board/file/api/routes.py
  - src/underrevision/board/file/api/schemas.py
  - src/underrevision/board/item/api/routes.py
  - src/underrevision/board/item/api/schemas.py
  - tests/board/file/api/test_routes.py
  - tests/board/item/api/test_routes.py

## T004 — 验证最终一致性与架构边界

- 执行状态：done
- 任务目标：覆盖失败恢复、跨 Board 复用、旧接口移除和完整回归
- 任务来源：Plan 要求对象孤儿可恢复且 OpenAPI 不暴露文件入口
- 涉及的文件：
  - tests/board/file/test_cleaner.py
  - tests/board/file/api/test_routes.py
  - tests/board/item/api/test_routes.py
  - tests/test_architecture.py
