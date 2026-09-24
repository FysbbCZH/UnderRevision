<!-- SPEC_BASELINE_START -->
# Spec 基线

- 同步时间：2026-09-25T02:44:05+08:00
- 状态：已完成

| Spec 路径 | SHA-256 |
|---|---|
| `specs/spec.md` | `d06db085f1604c65f49d8278a745b824e148cb558b4809b0adf1b31374596b1a` |
| `specs/auth/spec.md` | `954486d1e931a4a1906ac3eb55e9df331a48ff97d6004bda29acbef7eccbc39e` |
| `specs/board/spec.md` | `c0fd3f4fa13873ca25bd5e79a22522c01b981fc1da7ca6063489ff1dd4d1a7ba` |
| `specs/board/spec.models.md` | `cc15d299fac59e33da92271050cc530c1a26b06727e6cfb9dfcb9ad72569b541` |
| `specs/board/directory/spec.directory.md` | `5eb387ea0b3b21ad90efcce51f3121ddc1ed7fdc4856a32abd1fe7c72cc357dc` |
| `specs/board/file/spec.md` | `9ee2d92829cc59559333e0ab7767daf4088ec1fb6217d25b06cf3c2f363f630a` |
| `specs/board/file/spec.models.md` | `19d9cb6d7dd5e36ab1724abedff23f53871d761ea086b887770f56c1f3d0f226` |
| `specs/board/item/spec.item.md` | `34b80ebde08d4d7793df66c208896705d623f701662f86bda8577900fb41ec33` |
| `specs/board/item/spec.item.snip.md` | `e9720200b8c93717fcf5b93a727bff2e1dfbaa6b79fcd23c194e097497f4393a` |
| `specs/persistence/db/spec.md` | `f590096d8fbf5e821f172421c8d7d1dd362e3bf605caba6865b5761a1f688894` |
| `specs/persistence/object-storage/spec.md` | `99110f6cf24a9c98279cec7400ccf548fe94435db1bd5605cc369061cd858b0d` |
| `specs/persistence/repository/spec.md` | `b3e565e32683032927f14618b8853fbfcf236c84602affd75b1f718da6ebfe84` |
<!-- SPEC_BASELINE_END -->

# Item/File 重构跨模块协调 Plan

## 1. 定位与状态

- 本文件只负责跨模块依赖、实施顺序和统一验收，不再承载各模块的详细设计。
- 工程师已明确不同模块的 Plan 应分别存放；详细计划拆分到：
  - `board/file/plan.md`：上传、下载、对象存储、孤儿扫描和 Snip 清理。
  - `board/item/plan.md`：Snip 模型/持久化、Item CRUD 和 SQLite 迁移。
  - `board/plan.md`：Board/Directory 删除与全局 Snip 的协同边界。
- 三份模块 Plan 均为 `待工程师审核`。旧根 Plan 的实现细节和旧批准全部失效。
- 当前工作区已有未提交的源码、测试和 Task 变更；Plan 同步不修改也不覆盖它们。

## 2. 共同不变量

1. Snip 不含 `board_id`，物理文件可由多个 Board 的 Item 引用；用户可见性仍通过 Board Item 控制。
2. 新文件先原子提交对象，再在 DB 事务中按 object_key 和 finger_print 复查并创建或激活 Snip。
3. Item 创建必须在同一 DB 事务中检查 ACTIVE Snip 并写入 Item。
4. ACTIVE Snip 无有效 Item 引用后转 REVOKE；宽限期后先删对象，再转 DELETE。
5. `snip/files` 下没有非 DELETE Snip 的对象由定时协程扫描，并补建 REVOKE Snip，而非直接删除。
6. Repository 只负责数据交互；上传、扫描、状态迁移和跨 Repository 流程由 Service/worker 编排。

## 3. 模块所有权

| 变更 | 唯一详细 Plan | 依赖 |
|---|---|---|
| ObjectStorage 原子提交、枚举、stat/open/delete | `board/file/plan.md` | persistence Spec |
| File API、上传恢复、孤儿扫描、物理清理 | `board/file/plan.md` | Item/Snip Repository |
| Snip 领域模型、schema、Repository、迁移 | `board/item/plan.md` | DB/Repository Spec |
| Item CRUD、ACTIVE 检查、墓碑和树查询 | `board/item/plan.md` | Board/Directory 模型 |
| Board 删除门禁、Directory 递归墓碑 | `board/plan.md` | Item/Snip 全局语义 |

同一实现点只在其所有者 Plan 中展开；其他 Plan 只声明依赖和验收接口，避免复制后漂移。

## 4. 实施顺序

1. 先实施 `board/item/plan.md` 的模型、schema、迁移和 Repository 端口，使全局 Snip 能被事务性查建和迁移。
2. 再实施 `board/file/plan.md` 的对象优先上传、恢复、孤儿扫描和清理，接入 Item 模块提供的 Snip 端口。
3. 实施 `board/item/plan.md` 的 Item CRUD 与树查询，并完成上传后创建 Item 的事务衔接。
4. 实施 `board/plan.md` 的 Board/Directory 删除协同。
5. 完成跨模块验收、全量测试、架构边界检查和 Spec 基线复核。

## 5. 统一验收

- 首次上传创建一个对象和一个 ACTIVE Snip；相同对象并发上传只保留一个对象和一个非 DELETE Snip。
- 对象成功但 DB 失败后，孤儿扫描最终补出 REVOKE Snip；重传可恢复为 ACTIVE。
- 跨 Board 的两个 Item 可引用同一 Snip，删除一个 Board 不影响另一个 Board 下载。
- 删除最后一个有效 Item 后，Snip 经 ACTIVE → REVOKE → DELETE，物理对象在宽限期后删除。
- Directory 删除保留 Directory/Item 墓碑；树查询仅显示 ACTIVE Item。
- SQLite 迁移保留既有 Item、Snip 和 legacy object key，并通过 `foreign_key_check`。
- 执行完整测试与 `git diff --check`，且不访问或修改真实业务 DATA_ROOT。

## 6. 冲突、风险与审核

- 已读取本基线中的全部 12 个 Spec；相邻前端项目是独立项目，未读取也不纳入本 Plan。
- 未发现阻塞性 Spec 冲突。孤儿扫描与上传并发时，扫描补出的 REVOKE Snip 由上传事务恢复为 ACTIVE，可以同时满足两条规范。
- SQLite 与文件系统不共享 ACID，只能依靠原子对象操作、DB 条件迁移、宽限期和幂等重试实现最终一致性。
- API、数据库表和 Snip 归属均有破坏性变化；回退必须同时恢复升级前数据库和对象目录备份。
- 审核记录：2026-09-25 按工程师要求把原根级详细 Plan 拆分为模块 Plan；当前尚未获得新基线和新结构下的编码批准。
