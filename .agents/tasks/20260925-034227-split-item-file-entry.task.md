# Task 批次：拆分文件类型 Item 入口

- 创建时间：2026-09-25T03:42:27+08:00
- Plan：.agents/plans/board/plan.md
- Plan 内容 SHA-256：07229851c9b151fb1ef9e97068e5326b13c48c1d9fddd9bfbe97fa67d7baf71a
- Spec 基线复核：passed
- 基线复核时间：2026-09-25T03:42:04+08:00
- 当前有效批次：是

## T001 — 拆分文件类型 Item 创建入口

- 执行状态：done
- 任务目标：将本地文件创建迁移到 items/files 并移除旧创建入口
- 任务来源：Plan 要求不同 Item 类型拥有独立请求模型和创建路径
- 涉及的文件：
  - src/underrevision/board/item/api/routes.py
  - tests/board/item/api/test_routes.py
  - tests/board/file/api/test_routes.py
