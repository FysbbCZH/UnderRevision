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
| `specs/board/item/spec.item.md` | `34b80ebde08d4d7793df66c208896705d623f701662f86bda8577900fb41ec33` |
| `specs/board/item/spec.item.snip.md` | `e9720200b8c93717fcf5b93a727bff2e1dfbaa6b79fcd23c194e097497f4393a` |
| `specs/persistence/db/spec.md` | `f590096d8fbf5e821f172421c8d7d1dd362e3bf605caba6865b5761a1f688894` |
| `specs/persistence/repository/spec.md` | `b3e565e32683032927f14618b8853fbfcf236c84602affd75b1f718da6ebfe84` |
<!-- SPEC_BASELINE_END -->

# Item 与全局 Snip Plan

## 1. 范围与状态

- 负责 Item/Snip 领域模型、SQLite schema/迁移、Repository/UoW、Item CRUD、树查询、墓碑和事务边界。
- 文件流、对象存储和孤儿扫描由 `../file/plan.md` 负责；本 Plan 提供其所需的 Snip 事务端口。
- Board/Directory 删除编排由 `../plan.md` 负责。
- 状态：待工程师审核。旧的 Board 作用域 Snip schema、Repository 和 Task 批次失效。

## 2. 领域和持久化

1. Snip 严格使用 Spec 字段并删除 `board_id`；Item 通过 `item_source_type=SNIP` 和 `item_source_id=snip_id` 关联。
2. 一个物理文件只能有一个非 DELETE Snip；数据库以 `object_key WHERE status <> 'DELETE'` 的部分唯一索引保证。
3. Snip Repository 提供按 id、`object_key + finger_print` 查询非 DELETE 记录、按 object_key 检测不变量冲突、创建、按旧状态/update_at 条件迁移、列出超期状态和刷新 update_at。
4. Repository 不计算 hash、不访问对象存储、不决定状态机；FileService/maintenance worker 负责业务编排。
5. Item Repository 只查询 ACTIVE Item、写入/修改 Item 和设置 DELETE 墓碑，并提供全局 ACTIVE Item 对 Snip 的引用检查。
6. 【自主设计】SQLite 写流程使用 `BEGIN IMMEDIATE`，使“检查 Snip 状态 + 创建 Item”以及 Snip 条件迁移在单库写并发下串行化；替代方案是 DEFERRED + 冲突重试。

## 3. Item 行为

1. 创建 Item 时，在一个事务内验证当前用户的 Board、活动目录、ACTIVE Snip，再插入 ACTIVE Item；Snip 不要求属于同一 Board。
2. Item 名称、目录、类别修改继续使用 revision/If-Match 乐观锁；文件内容不可修改。
3. 树查询只返回 ACTIVE Item，按 Directory 树组织；根目录保持对用户透明。
4. 删除 Item 只把状态改为 DELETE 并保留墓碑，不直接操作 Snip 或物理对象；维护协程随后根据全局有效引用处理 Snip。
5. 多个 Board/Directory 中的 Item 可引用同一 Snip；只有最后一个 ACTIVE 引用消失后，文件模块才允许把 Snip 转 REVOKE。

## 4. SQLite 迁移

1. 识别旧 `snips.board_id` 结构，事务内重建无 Board 外键的新表并原样复制 snip_id、元数据、状态、object_key 和 update_at。
2. 安全重建受 Snip 外键影响的 items 表，保留 Item 记录、revision、状态和墓碑；完成后运行 `PRAGMA foreign_key_check`。
3. 删除 Board+fingerprint 旧唯一索引，建立非 DELETE object_key 部分唯一索引；finger_print 保留普通诊断索引。
4. 【自主设计】legacy `boards/{board_id}/...` object key 原样保留，不在 schema 初始化中搬移 Blob；新上传才使用 `snip/files/...`。
5. 【自主设计】历史 PENDING Snip 迁移为 REVOKE 并保留 update_at；新上传不再创建 PENDING，REVOKE 可由重传恢复或由清理器收尾。
6. 建索引前检测历史重复 object_key；发现冲突时启动失败并报告，不静默合并、删除或改名。
7. 迁移必须幂等，并覆盖空库、旧库、新库重复初始化和事务回滚测试。

## 5. 为 File 模块提供的事务能力

1. 按 `object_key + finger_print` 获取非 DELETE Snip，并能识别同 key 不同指纹的数据不变量冲突。
2. 创建 ACTIVE 或 REVOKE Snip；创建时由唯一约束吸收并发，调用方可重读收敛。
3. ACTIVE 刷新、REVOKE → ACTIVE、ACTIVE → REVOKE、REVOKE → DELETE 均使用条件更新。
4. 列出指定状态且早于 cutoff 的 Snip，并限制批次大小。
5. 判断一个 Snip 是否仍被任意 Board 的 ACTIVE Item 引用。
6. 所有端口不接受 board_id/creator_id 作为 Snip 归属过滤条件。

## 6. 实施步骤与验证

1. 修改 Snip/Item 模型、API schema 和端口，消除 Snip 的 Board 归属。
2. 实现 schema 创建、兼容迁移、索引和 UoW 事务模式。
3. 重构 Snip/Item Repository，补齐孤儿扫描和清理所需的条件方法。
4. 重构 ItemService/QueryService/API，保持元数据 CRUD、墓碑和 ACTIVE-only 树查询。
5. 验证跨 Board 共享、ACTIVE 检查与写入原子性、并发唯一冲突、最后引用判断、迁移和 foreign key 完整性。

## 7. 风险、回退与审核重点

- schema 重建和全局唯一索引具有破坏性，真实升级前必须同时备份 DB 和对象目录。
- Snip 全局共享不等于公开访问；真实多用户所有权/ACL 不在 MVP 内，下载仍经 Board Item。
- 回退旧版本必须恢复旧 DB；旧代码无法读取无 `board_id` 的 Snip 结构。
- 待审核自主设计：IMMEDIATE 事务、部分唯一索引、legacy key 保留、历史 PENDING → REVOKE、既有 revision/If-Match 语义保留。
- 审核记录：2026-09-25 从原根 Plan 拆分；尚未批准编码。
