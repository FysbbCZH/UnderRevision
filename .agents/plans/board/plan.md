<!-- SPEC_BASELINE_START -->
# Spec 基线

- 同步时间：2026-09-25T03:36:00+08:00
- 状态：已完成

| Spec 路径 | SHA-256 |
|---|---|
| `specs/spec.md` | `d06db085f1604c65f49d8278a745b824e148cb558b4809b0adf1b31374596b1a` |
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

# Item 包装全部文件能力 Plan

## 1. 范围与状态

- 本 Plan 负责 File 与 Item 的跨模块创建事务及全部公开文件接口边界，因此放在两者最低共同目录 `.agents/plans/board/plan.md`；不把细节重新堆回项目根 Plan，也不复制到 File/Item 两份 Plan。
- 对外只存在 Item 资源操作。上传、下载和删除文件均必须通过带 `board_id`、`item_id` 的 Item API 表达；Snip、object key 和对象存储操作继续作为内部实现。
- 本次用文件类型专用的 Item 子路径，一个请求完成“上传本地文件并创建 Item”；废弃现有独立 `POST /api/v1/files` 与先取得 `snip_id` 再创建 Item 的两段式公开流程。
- 保留 Item 查询、树查询、元数据修改、逻辑删除，以及通过 Item 下载内容；不支持文件内容更新、直接 Snip 查询、直接物理文件删除或恢复 API。
- 不修改 Snip schema、object key、孤儿扫描和宽限期状态机；只重构创建用例、公开路由、事务边界和相关测试。
- 不修改相邻前端项目。前端是独立项目，需要另行建立自己的 Spec/Plan 才能适配该破坏性 API 变化。
- 当前状态：待工程师审核；原 File Plan 中顶层 raw-body 上传接口的自主设计被本 Plan 废弃，旧批准不适用于本次重构。

## 2. 实际读取的 Spec 与关系

| Spec | 与本次修改的关系 |
|---|---|
| `specs/spec.md` | 模块化、领域模型、事件记录、注释及单方法长度约束 |
| `specs/board/spec.md` | Item 必须位于 Board 用户可见边界 |
| `specs/board/spec.models.md` | Item、来源类型、状态、类别及 revision 字段 |
| `specs/board/directory/spec.directory.md` | Item 默认进入根目录，显式目录必须属于同一 Board |
| `specs/board/file/spec.md` | 对象优先上传、Snip 复用/恢复、被动删除及孤儿补登记 |
| `specs/board/file/spec.models.md` | FileManageContext 不携带 Board 字段，文件操作使用领域上下文 |
| `specs/board/item/spec.item.md` | 本地文件是当前唯一 Item 来源；创建要求最终一致性及 DB 事务 |
| `specs/board/item/spec.item.snip.md` | Snip 字段、状态与宽限期 |
| `specs/persistence/db/spec.md` | SQLite 事务和 provider 边界 |
| `specs/persistence/object-storage/spec.md` | Blob 只进入对象存储，DB 仅保存稳定映射 |
| `specs/persistence/repository/spec.md` | 跨 Repository 流程由 Service 编排并控制事务 |

未读取 `specs/auth/spec.md`：本次不改变当前用户、鉴权或身份模型。已枚举但未读取相邻前端项目规范，因为它不属于本后端项目。

## 3. 冲突与缺口检查

### 3.1 无阻塞冲突

1. File Spec 要求对象持久化后，在 DB 事务中按 object key 和 fingerprint 创建或激活 Snip。
2. Item Spec 要求在 DB 事务中确认 Snip 为 ACTIVE 后创建 Item，并允许对象成功而 Item 失败。
3. 两者可在同一个短 DB 事务中顺序满足：先复查并创建/激活 Snip，再确认其 ACTIVE，随后写入 Item，最后一次提交。对象存储仍先于该事务完成，因此没有跨文件系统与 SQLite 的伪 ACID 承诺。
4. “文件管理是 Item 管理的一部分”和“当前只实现本地文件上传”支持取消独立文件入口；Spec 没有要求公开 `/files` 或按 `snip_id` 的 API。

### 3.2 Spec 未约束事项

- Spec 未规定 HTTP 路径、上传编码、字段承载方式、响应 DTO、兼容期和幂等键。本 Plan 采用第 4、8 节的最小自主设计。
- Spec 未要求请求级幂等键；同一用户重复提交两次成功请求可以创建两个 Item，它们复用同一个全局 Snip。

## 4. 唯一公开接口边界

### 4.1 创建本地文件 Item

**【自主设计】** 在 Item 资源下按类型拆分创建入口；本地文件使用 multipart 一步创建：

```http
POST /api/v1/boards/{board_id}/items/files
Content-Type: multipart/form-data
```

- `files` 是 Item 创建类型入口，不是独立文件资源；后续可平行增加 `items/links`、`items/generated` 等类型入口，而无需让一个路由兼容互不相同的请求体。
- 通用 Item 集合和单项路径不增加类型分段，查询、目录树、修改和删除仍使用 `/items/tree`、`/items/{item_id}`。

表单字段：

| 字段 | 类型 | 必填 | 语义 |
|---|---|---:|---|
| `file` | file | 是 | 本地文本文件；multipart filename 作为 FileManageContext.file_name |
| `finger_print` | string | 是 | 前端计算的小写 SHA-256，后端流式复算 |
| `size` | integer | 是 | 前端声明的字节数，后端流式复核 |
| `item_name` | string | 是 | Item 逻辑名称，不等同于物理文件名 |
| `directory_id` | string | 否 | 缺省时映射到透明根目录 |
| `categories` | repeated string | 否 | 缺省为 `ALL`；沿用现有类别约束 |

- 成功统一返回 `201 ItemResponse` 和当前 Item revision 的 `ETag`；即使复用已有 Snip，本请求仍创建了新 Item，所以不返回 200。
- 响应不返回独立 Snip DTO、object key 或“是否新建 Snip”标志；Item 的 `item_source_id` 仍按领域模型保留关联 ID。
- multipart filename 必须是安全单文件名；不再接受重复的独立 `file_name` 字段，避免两处名称不一致。
- 引入 FastAPI multipart 所需的最小运行时依赖并同步锁文件；上传继续使用临时文件/分块读取，不能把完整内容加载进内存。

### 4.2 其余 Item 包装的文件能力

| 能力 | 唯一公开接口 | 约束 |
|---|---|---|
| 下载文件 | `GET /api/v1/boards/{board_id}/items/{item_id}/content` | 先校验 Board 和 ACTIVE Item，再校验 ACTIVE Snip 与对象完整性 |
| 查询文件型 Item | `GET /api/v1/boards/{board_id}/items/{item_id}`、`GET .../items/tree` | 只返回 Item 视图，不开放 Snip 查询 |
| 修改 Item 元数据 | `PATCH /api/v1/boards/{board_id}/items/{item_id}` | 仅名称、目录、类别；不修改或替换文件内容 |
| 删除文件型 Item | `DELETE /api/v1/boards/{board_id}/items/{item_id}` | 只将 Item 标记 DELETE；物理文件由零引用维护任务延迟清理 |

- 移除顶层 `POST /api/v1/files`，且不得新增脱离 Item 的 `/files`、任何 `/snips`、按 `snip_id` 下载/删除/查状态等公开接口；`/items/files` 仅创建并返回 Item。
- 将当前位于 File router 的 Item content 下载路由归入 Item router；File 模块保留内部 service、对象存储 adapter、Snip Repository 和 maintenance worker，不因隐藏 API 而取消领域边界。
- OpenAPI 必须只展示 Item 包装后的文件能力；旧接口直接返回 404，不保留兼容别名或重定向。

## 5. 创建用例与事务边界

### 5.1 对象写入前

1. 在不持有 SQLite 写锁的情况下，校验 Item 名称、类别、文件名、声明大小和 fingerprint。
2. 只读校验 Board 可见性及目标目录归属，尽早拒绝确定性错误，避免无意义孤儿对象。
3. 该预校验不能替代最终事务内复查；目录或 Board 可能在上传期间发生变化。

### 5.2 对象准备

1. File 内部能力按 object key/fingerprint 查找非 DELETE Snip。
2. ACTIVE 且对象完整：不重复写对象，保留到最终事务刷新 ACTIVE 状态。
3. REVOKE 且对象完整：不重复写对象，保留到最终事务恢复 ACTIVE。
4. REVOKE 且对象损坏：严格按“删除对象 → Snip 转 DELETE”完成后，再上传新对象。
5. 全新文件或需要重建时，异步分块写临时文件，复核 UTF-8、size 和 SHA-256，再原子不覆盖提交到规范 object key。
6. 并发请求发现对象已由另一请求提交时，校验实际对象后继续，不把正常竞争返回给客户端。

### 5.3 单个最终 DB 事务

对象完整后开启 `IMMEDIATE` UoW，并在同一连接、同一事务中：

1. 再次校验 Board 与目录，生成 Item 的最终目录、类别和 revision。
2. 按 object key/fingerprint 复查非 DELETE Snip：不存在则新增 ACTIVE；存在则条件更新为 ACTIVE 并刷新 `update_at`；object key 对应不同 fingerprint 时失败。
3. 使用该 ACTIVE Snip 的 ID 插入 ACTIVE Item。
4. 一次提交 Snip 与 Item；任何校验、唯一约束或 Item 写入失败都回滚本事务中的 Snip 变化和 Item 写入。

### 5.4 跨存储失败收敛

- 对象写入失败：不创建/修改 Snip 和 Item，清理临时文件。
- 对象成功但最终 DB 事务失败：请求整体失败，不留下 Item，也不提交本事务中的 Snip；正式对象作为孤儿保留，由现有扫描器补建 REVOKE，或由客户端重试恢复。
- 已有 ACTIVE/REVOKE Snip 被复用但 Item 写入失败：最终事务回滚状态刷新，不产生半个 Item。
- Item 删除不直接操作 Snip 或对象；现有 maintenance 依据全局 ACTIVE Item 引用数执行 ACTIVE → REVOKE → DELETE。

## 6. 模块职责调整

1. Item API 成为唯一公开入口，负责解析 multipart、设置 ETag，并调用一个“创建本地文件 Item”的应用用例。
2. Item 应用层拥有组合用例和最终 UoW：协调 Board/Directory 校验、File 内部对象准备、Snip 收敛和 Item 插入，不把跨模块业务塞入 router 或 Repository。
3. FileService 拆分为可复用的内部步骤：
   - 对象准备/恢复，不提交最终 ACTIVE Snip；
   - 在调用方提供的 UoW 内复查并创建/激活 Snip，不自行 commit；
   - 通过 Item 下载内容。
4. Item 现有查询、修改、删除规则保持内聚；创建规则与 multipart 组合用例共享名称、目录、类别规范化，禁止复制两套校验。
5. BoardUnitOfWork 继续作为最终组合事务，暴露 boards、directories、snips、items；File maintenance 仍使用最小 FileUnitOfWork。
6. File router 不再注册；文件领域错误仍可从 Item 路由产生并使用稳定错误信封。
7. 事件日志使用一次请求 trace：至少记录组合创建开始/成功/失败、对象准备、Snip 收敛和 Item 写入；请求事件使用当前用户，后台维护继续使用 system。

## 7. 实施步骤与验证

### 步骤 1：冻结公开合同

- 用 OpenAPI/API 测试固化文件类型 multipart `POST .../items/files`、Item content 下载和旧顶层 `/files` 不存在。
- 增加 multipart 依赖，定义表单解析和稳定错误合同。

验证：OpenAPI 中只允许 Item 命名空间内的 `/items/files`，不存在顶层 `/files`、任何 `/snips` 或直接物理文件操作路径；非法/缺失表单字段使用稳定 422 信封。

### 步骤 2：重构 File 内部准备能力

- 把当前独立上传中的校验、对象复用、REVOKE 恢复和原子提交拆成不暴露 HTTP 的内部步骤。
- 让最终 Snip 收敛接受外部 UoW 且不自行提交，为 Snip + Item 单事务提供基础。

验证：全新、ACTIVE 复用、REVOKE 完整恢复、REVOKE 损坏重建、并发 object install、取消和完整性失败均不回退现有行为。

### 步骤 3：实现组合创建事务

- Item 应用层完成预校验、对象准备、最终事务复查、Snip 收敛和 Item 插入。
- 删除原先接收 `snip_id` 的公开创建合同；内部 Item 记录仍引用最终 Snip ID。

验证：成功请求只需一个 HTTP 调用并返回可立即查询/下载的 ACTIVE Item；Snip 和 Item 不会出现部分 DB 提交。

### 步骤 4：收拢所有公开文件能力

- 把 content 下载端点移动到 Item router。
- 从应用装配中移除 File router，清理仅供独立上传使用的 SnipResponse/API schema。
- 确认删除、查询、下载都只能从 Item ID 进入；maintenance 保持内部定时任务。

验证：旧 `POST /api/v1/files`、历史 prepare/PUT/status 及假设的 `/snips` 路径均为 404，且不出现在 OpenAPI。

### 步骤 5：最终一致性与回归

- 验证对象成功但 DB 失败后没有 Item/非 DELETE Snip，孤儿扫描可补建 REVOKE，重试组合请求可创建 Item 并恢复 ACTIVE。
- 验证两个 Board 上传同一内容时复用一个 Snip、分别创建 Item；删除一侧不影响另一侧下载。
- 验证删除最后一个 Item 后，maintenance 按宽限期清理对象和 Snip。
- 运行完整测试、架构边界测试、OpenAPI 路径断言、`git diff --check` 和全部适用 Spec 基线复核。

## 8. 自主设计项

1. **【自主设计】`POST /api/v1/boards/{board_id}/items/files` 使用 multipart。** 类型分段让未来不同 Item 来源拥有各自请求模型，同时所有入口仍归属于 Item；一个请求可同时携带文件和 Item 元数据。
2. **【自主设计】multipart filename 是唯一物理文件名来源。** 不再增加 `file_name` 表单字段，从合同上消除两个名称不一致；Item 逻辑名称仍由 `item_name` 单独提供。
3. **【自主设计】成功只返回 Item。** Snip 是内部物理记录，不提供独立响应；保留 Item 领域模型已有的 `item_source_id`。
4. **【自主设计】先只读预校验，再进行对象 I/O，最后短写事务复查。** 替代方案是在整个上传期间持有 SQLite 写锁，但会阻塞其他写请求且不必要。
5. **【自主设计】不增加 UploadIntent、补偿队列或请求幂等键。** 现有孤儿扫描已经覆盖对象成功/DB 失败；重复成功请求创建不同 Item 并共享 Snip，符合 0..N 引用模型。
6. **【自主设计】旧独立文件 API 立即删除，不提供兼容窗口。** 这是工程师明确要求“不提供单独文件操作接口”的直接结果；回退只需恢复旧路由和创建编排，不涉及数据迁移。
7. **【自主设计】跨模块组合逻辑归 Item 应用层，File 模块只暴露内部对象/Snip 能力。** 对外资源和最终返回值均为 Item，这能保持 API 与领域入口一致；替代方案让 FileService 直接创建 Item 会反向扩大 File 模块职责。

## 9. 风险、回退与审核

- **破坏性 API：** 当前已实现的 `POST .../items` 将移动到 `POST .../items/files`，不保留旧创建别名；相邻前端项目不在本 Plan 内，必须单独同步。
- **multipart 资源消耗：** 框架可能先把上传内容 spool 到临时文件；实现仍需限制声明大小、分块读取并清理临时资源，不能把完整文件载入内存。
- **跨存储非 ACID：** 成功语义可保证 Item 与 Snip DB 原子，但无法保证对象存储和 SQLite 原子；孤儿扫描仍是必要恢复机制。
- **并发：** 扫描器、重复上传和最后引用清理可能竞争；最终事务必须使用 object key 唯一约束、状态条件更新和 IMMEDIATE 锁收敛。
- **回退：** 本次不修改 schema 和 object key。回退代码前停止应用维护协程，恢复旧路由/服务组合即可；已存在对象和 Snip 仍兼容现有清理器。
- 没有待工程师补充的阻塞性 Spec 问题；请重点审核类型路径命名、旧创建路径立即删除、成功响应只返回 Item，以及组合逻辑归 Item 应用层。
- 审核记录：2026-09-25 根据工程师“所有文件操作必须包装到 Item 接口”的要求实质性重写本 Plan，并完成上一批编码。
- 审核记录：2026-09-25 根据工程师“API 入口按类型分离”的要求，将文件创建入口调整为 `/items/files`；本次变更尚未批准编码。
