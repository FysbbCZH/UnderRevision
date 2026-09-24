<!-- SPEC_BASELINE_START -->
# Spec 基线

- 同步时间：2026-09-25T02:44:05+08:00
- 状态：已完成

| Spec 路径 | SHA-256 |
|---|---|
| `specs/spec.md` | `d06db085f1604c65f49d8278a745b824e148cb558b4809b0adf1b31374596b1a` |
| `specs/auth/spec.md` | `954486d1e931a4a1906ac3eb55e9df331a48ff97d6004bda29acbef7eccbc39e` |
| `specs/board/spec.models.md` | `cc15d299fac59e33da92271050cc530c1a26b06727e6cfb9dfcb9ad72569b541` |
| `specs/board/file/spec.md` | `9ee2d92829cc59559333e0ab7767daf4088ec1fb6217d25b06cf3c2f363f630a` |
| `specs/board/file/spec.models.md` | `19d9cb6d7dd5e36ab1724abedff23f53871d761ea086b887770f56c1f3d0f226` |
| `specs/board/item/spec.item.md` | `34b80ebde08d4d7793df66c208896705d623f701662f86bda8577900fb41ec33` |
| `specs/board/item/spec.item.snip.md` | `e9720200b8c93717fcf5b93a727bff2e1dfbaa6b79fcd23c194e097497f4393a` |
| `specs/persistence/db/spec.md` | `f590096d8fbf5e821f172421c8d7d1dd362e3bf605caba6865b5761a1f688894` |
| `specs/persistence/object-storage/spec.md` | `99110f6cf24a9c98279cec7400ccf548fe94435db1bd5605cc369061cd858b0d` |
| `specs/persistence/repository/spec.md` | `b3e565e32683032927f14618b8853fbfcf236c84602affd75b1f718da6ebfe84` |
<!-- SPEC_BASELINE_END -->

# File 上传、孤儿扫描与清理 Plan

## 1. 范围与状态

- 负责 File API、FileService、ObjectStorage 端口/本地实现、上传恢复、下载、孤儿扫描和 Snip 物理清理。
- Snip 模型、SQLite schema/迁移、Repository 实现和 Item CRUD 由 `../item/plan.md` 负责；本 Plan 只声明所需端口。
- Board/Directory 删除协同由 `../plan.md` 负责。
- 不支持文件内容更新、远程对象存储、分片上传、多实例协调、真实鉴权或文件版本。
- 状态：待工程师审核。原 Plan 中“不实现孤儿扫描、只依赖客户端重试”的设计已被新 Spec 废弃。

## 2. Spec 结论与冲突检查

1. 文件对象对应唯一 Snip，但可被 0..N 个 Item 引用；Snip 不携带 Board 字段。
2. 新上传顺序是临时文件 → object key 原子提交 → DB 事务按 object_key 和 finger_print 复查并创建或激活 Snip。
3. ACTIVE 可直接复用并刷新 `update_at`；REVOKE 对象完整时恢复 ACTIVE，损坏时依次删除对象、将 Snip 转 DELETE，再重走新增。
4. 清理器处理 ACTIVE 零引用和 REVOKE 超期删除；孤儿扫描器处理“对象存在但无非 DELETE Snip”的反向不一致。
5. 孤儿对象不能直接删除，应在事务内复查并补建 REVOKE Snip，使其进入统一宽限期。
6. 未发现阻塞冲突。扫描器与上传器竞争时，谁先提交 Snip 都可收敛：ACTIVE 使扫描跳过；REVOKE 由上传事务恢复为 ACTIVE。

## 3. ObjectStorage 合同

1. 保留流式 open/stat、幂等 delete、路径校验和完整性错误。
2. 新增不覆盖的原子提交操作：同目录临时文件安装到最终 object key，返回 `created` 或 `already_exists`；禁止检查后覆盖。
3. 新增受前缀约束的枚举能力，只返回 `snip/files/` 下已经原子提交的普通最终对象，不返回 `.part`、目录、符号链接或前缀外路径。
4. 枚举项至少包含 `object_key` 和 `size`；finger_print 通过流式读取内容计算，不能信任文件名。
5. 所有 key 必须经过统一规范化，拒绝绝对路径、`..`、控制字符和符号链接逃逸。
6. 【自主设计】端口使用可分页/可迭代的 `list_objects(prefix)` 语义；本地实现逐项枚举，调用方分批处理，避免一次性把全目录载入内存。替代方案是一次性 list，未来可兼容分页 provider，因此当前选择可迭代接口。

## 4. 上传与恢复

1. 校验文件名、声明大小、SHA-256 和 UTF-8 文本；异步接收 raw body 到唯一临时文件，边写边计算大小和指纹。
2. 生成 `snip/files/{sha256}-{safe_file_name}`，使用原子不覆盖操作提交；失败或取消必须清理临时文件。
3. `already_exists` 是并发正常结果；stat/open 校验实际内容与声明一致后继续，不返回竞争冲突。
4. 对象提交并完成实际内容校验后，开启 DB 事务按 object_key 和 finger_print 复查：
   - 不存在匹配的非 DELETE Snip：创建 ACTIVE；
   - 已有匹配的非 DELETE Snip：条件更新为 ACTIVE 并刷新 `update_at`，覆盖扫描器提前补建 REVOKE 的竞争窗口；
   - 同一 object_key 已存在不同 finger_print 的非 DELETE Snip：视为数据不变量损坏并返回稳定错误，不覆盖对象。
5. 对象成功但 DB 失败时保留对象并返回 500；客户端可重试，后台孤儿扫描也可补建 REVOKE，因此不再永久依赖客户端重试。
6. 【自主设计】继续采用顶层 `POST /api/v1/files`、查询参数元数据和 `application/octet-stream` raw body；移除 prepare/PENDING/PUT content 旧接口。该选择可避免在对象落盘前创建 Snip。
7. 【自主设计】不新增 UploadIntent/Session 表；Spec 已明确用对象枚举补建 REVOKE 实现最终一致性，额外状态表会扩大当前 MVP。

## 5. 孤儿扫描

### 5.1 候选定义

- 只扫描新规范管理的 `snip/files/` 前缀；历史 `boards/...` key 仍可由既有 Snip 下载和清理，但不属于本次扫描范围。
- 对每个最终对象先按 object_key 查询非 DELETE Snip；存在则跳过。
- 不以单次查询结果直接写库：计算内容 SHA-256、解析文件名和 size 后，必须在 DB 事务内再次按 object_key 复查。
- 复查仍不存在非 DELETE Snip 时，创建 REVOKE Snip，`update_at` 使用当前时间，从而获得完整 grace period。

### 5.2 对象解析和异常处理

1. object key 必须符合 `snip/files/{64位小写十六进制SHA-256}-{安全文件名}`。
2. 固定读取 64 位 hash 和其后的单个分隔符，剩余部分完整作为文件名，允许文件名自身包含 `-`。
3. 内容 SHA-256 必须与 key 中 hash 一致；size 来自实际对象，name 来自 key。
4. 【自主设计】格式非法、名称非法、读取失败或 hash 与 key 不一致的对象只记录稳定错误事件并保留原物，不创建不满足 object_key 规范的 Snip，也不由扫描器删除。这样不会把未知/损坏对象伪装成可恢复记录，后续可人工审查。

### 5.3 并发与最终一致性

1. 扫描补建使用 IMMEDIATE DB 事务：按 object_key 和实际 finger_print 复查后插入 REVOKE；非 DELETE object_key 唯一约束吸收并发扫描。
2. 若上传先创建 ACTIVE，扫描事务复查后跳过；若扫描先创建 REVOKE，上传事务按“已有恢复”将其转 ACTIVE。
3. REVOKE 不会立即物理删除；即使它来自上传的 DB 失败窗口，也至少经过 Snip grace period，为客户端重试留出恢复时间。
4. 【自主设计】单进程 MVP 中由同一个 `SnipMaintenance` 后台协程顺序执行状态清理和孤儿扫描，避免两个维护任务互删；上传仍可并发，通过 DB 条件更新和原子对象提交收敛。多实例协调不在本次范围。
5. 【自主设计】扫描周期复用当前 Snip maintenance 的轮询周期，不新增 Spec 未声明的配置项；grace period 继续使用 `object_config.grace_period.snip`。

## 6. REVOKE 清理与下载

1. ACTIVE Snip 超过 grace period 且没有任何 ACTIVE Item 引用时，事务内条件转 REVOKE。
2. REVOKE 超过 grace period 时先幂等删除对象，成功或已不存在后再条件转 DELETE。
3. 扫描产生的 REVOKE 与正常零引用 REVOKE 共用同一删除链路，不增加第二套状态。
4. 下载必须先通过路径中的 Board/Item 找到 ACTIVE Item，再确认 Snip ACTIVE 和对象完整；不得开放按 snip_id 的公共下载。
5. 后台事件使用 `user_id=system`；请求事件使用 mock 用户并完整携带 FileManageContext（不含 Board）。

## 7. 实施步骤与验证

1. 重构 ObjectStorage 端口与 Local provider：原子不覆盖提交、受限枚举、路径安全、流式 hash。
   - 验证并发首胜、already_exists、前缀限制、临时文件过滤、符号链接/遍历拒绝和大文件迭代。
2. 重构 FileService/API：ACTIVE 复用、REVOKE 恢复、对象优先提交和 DB 查建收敛。
   - 验证首次 201、复用/恢复 200、完整性错误、DB 故障保留对象和重试成功。
3. 扩展维护协程：扫描对象、双重 DB 检查、补建 REVOKE，再执行既有生命周期清理。
   - 验证纯孤儿补建、已有 ACTIVE/REVOKE 跳过、扫描/上传两种时序、重复扫描幂等和宽限期删除。
4. 补齐下载、日志、架构和 OpenAPI 测试。
   - 验证跨 Board 共享 Snip 仍只能经各自 ACTIVE Item 下载，稳定错误不泄漏全局 Snip。

## 8. 风险、回退与审核重点

- 枚举和计算 hash 会产生 I/O 压力；必须分批/迭代并避免阻塞事件循环。
- SQLite 与对象存储不共享 ACID；本设计保证幂等和最终收敛，不宣称分布式强事务。
- 扫描仅覆盖 `snip/files/`，不会自动接管 legacy 或未知前缀对象。
- 回退前需停止维护协程；已补建的 REVOKE Snip 可以保留，由旧版本兼容性决定是否同时恢复 DB 备份。
- 待审核自主设计：可迭代 `list_objects`、异常对象保留、单维护协程顺序执行、复用轮询周期、顶层 raw-body API、不引入 UploadIntent。
- 审核记录：2026-09-25 根据新增孤儿扫描 Spec 从根 Plan 拆分并重写；尚未批准编码。
