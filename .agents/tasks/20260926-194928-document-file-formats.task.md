# Task 批次：扩展文档文件格式

- 创建时间：2026-09-26T19:49:28+08:00
- Plan：.agents/plans/board/plan.md
- Plan 内容 SHA-256：99c9b454c4d35e68d1432e292d7080f1b38e618ae52e031c95d03459beadfc9b
- Spec 基线复核：passed
- 基线复核时间：2026-09-26T19:49:28+08:00
- 当前有效批次：是

## T001 — 建立文档格式流式校验

- 执行状态：done
- 任务目标：集中识别并流式校验文本、PDF、DOC、DOCX
- 任务来源：Plan 步骤 1 要求格式规则内聚且不得整文件载入内存
- 涉及的文件：
  - src/underrevision/board/file/format.py
  - tests/board/file/test_format.py

## T002 — 分离 Blob 完整性与格式规则

- 执行状态：done
- 任务目标：对象存储接收通用 Blob，FileService 负责格式边界
- 任务来源：Plan 步骤 2 要求保持生命周期并移除存储层文本特化
- 涉及的文件：
  - src/underrevision/board/file/ports/object_storage.py
  - src/underrevision/board/file/persistence/local/object_storage.py
  - src/underrevision/board/file/service.py
  - src/underrevision/board/file/api/errors.py
  - tests/board/file/test_local_storage.py
  - tests/board/file/test_service.py

## T003 — 完成下载合同与 API 回归

- 执行状态：done
- 任务目标：按文档格式返回 MIME 并覆盖上传下载完整链路
- 任务来源：Plan 步骤 3 至 4 要求冻结 API、错误和生命周期回归
- 涉及的文件：
  - src/underrevision/board/item/api/routes.py
  - tests/board/file/api/test_routes.py
