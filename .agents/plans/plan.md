<!-- SPEC_BASELINE_START -->
# Spec 基线

- 同步时间：2026-09-22T20:30:16+08:00
- 状态：已完成

| Spec 路径 | SHA-256 |
|---|---|
| `specs/spec.md` | `d06db085f1604c65f49d8278a745b824e148cb558b4809b0adf1b31374596b1a` |
| `specs/auth/spec.md` | `954486d1e931a4a1906ac3eb55e9df331a48ff97d6004bda29acbef7eccbc39e` |
| `specs/board/spec.md` | `c0fd3f4fa13873ca25bd5e79a22522c01b981fc1da7ca6063489ff1dd4d1a7ba` |
| `specs/board/spec.directory.md` | `5f9b09df4849a38ffa29f61fc2d946821cb755caa9b04b73802e22c667cf1f84` |
| `specs/board/spec.models.md` | `de428f4ce1ebfd2a5086739b73e89cbcaf6a763b41fc957aa964041952855b06` |
| `specs/persistence/db/spec.md` | `f590096d8fbf5e821f172421c8d7d1dd362e3bf605caba6865b5761a1f688894` |
| `specs/persistence/repository/spec.md` | `b3e565e32683032927f14618b8853fbfcf236c84602affd75b1f718da6ebfe84` |
<!-- SPEC_BASELINE_END -->

# Board Directory 管理实现 Plan

## 1. 当前结论与状态

- **可执行性：可执行。** 当前 Directory Spec 已明确根目录、Board 归属、默认父目录、同 Board 不变量、同级名称唯一、改名、移动、防止移动到自身子孙、树查询、递归删除、根目录透明和最大深度，能够形成完整的目录管理闭环。
- **冲突检查：无 Spec 语义冲突。** 根 Spec、Board 主规范、Directory 子规范、领域模型、SQLite 和 Repository 职责可以同时满足。
- **本次范围：只实现目录。** Item、File、Object Storage、Category、Knowledge 和 Prod 均不实现；目录树中的 Item 投影以及目录删除时的 Item/Blob 清理由未来 Item/File Plan 补齐。
- **现有基础：可复用。** 当前已有 Board CRUD、根目录表、SQLite Unit of Work、Repository/Service 分层、固定 MVP 用户、trace 和结构化事件日志。
- **现有实现必须修正。** 当前根目录名称为 `/`，与 Spec 要求的 `~/` 不一致；当前 `Directory` 字段为 `directory_id/directory_name/parent_directory_id`，与 Spec 的 `dir_id/dir_name/parent_id` 不一致。实现阶段必须迁移现有根目录名称并重构领域模型，不能保留旧行为覆盖新 Spec。
- **当前状态：待工程师审核，禁止编码。** 工程师明确批准本 Plan 后，才移交 `dev-by-spec-coding` 复核基线、创建新 Task 批次并实施。

## 2. 本次范围与非目标

### 2.1 目标

1. 支持非根目录的创建、单项查询、整树查询、改名、移动和递归删除。
2. 所有 API 都携带 `board_id`，并验证当前 MVP 用户对 Board 及目录的可见性。
3. 维护父子目录同属一个 Board、同级名称不重复、目录树无环、根目录不可操作和最大深度限制。
4. 每个写操作在单个 SQLite 事务内全部成功或全部回滚。
5. 复用现有模块边界、Unit of Work 和事件日志，不把业务规则塞入 Repository。
6. 修正现有根目录名称和领域模型字段与当前 Spec 的偏差。

### 2.2 非目标

- 不修改 `specs/`。
- 不实现 Item、文件上传/下载、对象存储、Category、Knowledge 或 Prod。
- 不在目录树响应中预建 Item DTO 或空的 Item 占位结构；组合目录与 Item 的树查询留待 Item Plan。
- 不处理目录删除时的 Item/Blob 清理；当前数据库尚不存在 Item。未来引入 Item 前必须重新同步删除流程，不能仅依赖目录外键级联。
- 不实现登录、鉴权、用户表或多用户权限；继续使用 `dev_user/dev123456`。
- 不增加新的第三方依赖，不改变数据库 provider，不读取相邻前端项目 Spec。
- 不提供批量创建、批量移动或批量删除目录。

## 3. 实际读取的 Spec 与作用

| Spec | 与本任务的关系 |
|---|---|
| `specs/spec.md` | Python/SQLite 技术边界、模块化、领域模型位置、事件日志和注释规范 |
| `specs/auth/spec.md` | 当前操作者固定为 `dev_user/dev123456`，无需用户表与鉴权 |
| `specs/board/spec.md` | Directory 位于 Board 边界，每个 Board 初始具有根目录 |
| `specs/board/spec.directory.md` | Directory CRUD、Board 校验、事务、防环、递归删除、根目录透明和最大深度 |
| `specs/board/spec.models.md` | `Directory` 字段、同级名称唯一及根目录名称为 `~/` |
| `specs/persistence/db/spec.md` | local 模式使用 SQLite，通过公共 DB 接口访问 |
| `specs/persistence/repository/spec.md` | Repository 只负责数据交互，service 控制业务规则和事务 |

已知但未纳入基线：

- `specs/board/spec.item.md`：只约束 Item 管理，本次明确不实现 Item。
- `specs/board/file/spec.md`、`specs/board/file/spec.models.md`：只约束文件管理。
- `specs/persistence/object-storage/spec.md`：目录操作不访问对象存储。

## 4. 核心领域规则

1. 每个 Board 恰有一个根目录；根目录 `dir_name == "~/"`、`parent_id is None`。
2. 根目录只作为内部容器：不出现在目录响应中，不接受查询、改名、移动或删除请求，也不向前端暴露根目录 ID。
3. 新目录唯一属于路径参数指定的 Board；未提供父目录时放到根目录。
4. 指定父目录时，父目录必须存在、属于同一 Board 且对当前用户可见。
5. 同一父目录下，规范化后的 `dir_name` 不得重复；不同父目录可以同名。
6. 非根目录可以改名和移动；一次 PATCH 可同时改名与移动，两项校验和写入在同一事务完成。
7. 目录不得移动到自身或任意子孙目录；移动子树后最深节点不得超过配置的最大深度。
8. 删除非根目录时，SQLite 外键递归删除全部子目录；根目录删除请求按“不可见”处理。
9. Board 存在任意非根目录时，继续沿用当前 `BOARD_NOT_EMPTY` 规则拒绝删除 Board。
10. 创建、改名、移动和删除均显式提交；任何领域错误或数据库错误触发完整回滚。

## 5. API 自主设计

统一前缀：`/api/v1/boards/{board_id}/directories`。路径中的 `board_id` 代表用户已进入的 Board 上下文，并用于每次资源验证。

| 方法与路径 | 请求 | 成功结果 | 语义 |
|---|---|---|---|
| `POST /api/v1/boards/{board_id}/directories` | `{ "dir_name": str, "parent_id": str \| null }` | `201 DirectoryResponse` | `parent_id` 缺省或为 `null` 时创建在根目录 |
| `GET /api/v1/boards/{board_id}/directories` | 无 | `200 DirectoryTreeResponse` | 返回用户可见的整棵目录树，不包含根目录 |
| `GET /api/v1/boards/{board_id}/directories/{dir_id}` | 无 | `200 DirectoryResponse` | 查询单个非根目录 |
| `PATCH /api/v1/boards/{board_id}/directories/{dir_id}` | `{ "dir_name"?: str, "parent_id"?: str \| null }` | `200 DirectoryResponse` | 至少提供一个字段；显式 `parent_id: null` 表示移动到根目录 |
| `DELETE /api/v1/boards/{board_id}/directories/{dir_id}` | 无 | `204` | 原子递归删除目录及全部子目录 |

### 5.1 响应结构

```json
{
  "dir_id": "dir-1",
  "dir_name": "references",
  "parent_id": null,
  "board_id": "board-1",
  "creator_id": "dev123456"
}
```

- 直接位于根目录下的目录对外返回 `parent_id: null`，避免泄露根目录 ID。
- 树响应为 `{ "directories": [DirectoryTreeNode, ...] }`；节点包含上述字段及 `children`。
- 空 Board 返回 `{ "directories": [] }`。
- 同层节点按规范化后的 `dir_name` 升序、再按 `dir_id` 升序，保证结果稳定。

### 5.2 校验与错误合同

| 情况 | HTTP | error code |
|---|---:|---|
| Board 不存在或不属于当前用户 | 404 | `BOARD_NOT_FOUND` |
| 目录不存在、属于其他 Board 或是根目录 | 404 | `DIRECTORY_NOT_FOUND` |
| 名称为空、超长或 PATCH 没有字段 | 422 | `INVALID_DIRECTORY_REQUEST` |
| 同级目录名称冲突 | 409 | `DIRECTORY_NAME_CONFLICT` |
| 移动到自身或子孙目录 | 409 | `DIRECTORY_CYCLE` |
| 创建或移动后超过最大深度 | 409 | `DIRECTORY_DEPTH_EXCEEDED` |

错误继续使用现有统一信封；未知异常仍返回稳定的 `INTERNAL_ERROR`，不泄漏内部文本。

## 6. 自主设计项

1. **【自主设计】API 使用 Board 嵌套资源路径。** 所有目录端点都包含 `board_id`，直接落实资源验证；替代方案是扁平 `/directories/{id}`，但会弱化 Board 边界。
2. **【自主设计】目录操作覆盖创建、单查、树查、改名、移动和递归删除。** 这是“目录各种操作”的最小完整闭环；批量接口延后，避免扩大范围。
3. **【自主设计】根目录完全从外部合同隐藏。** Board API 删除 `root_directory_id` 字段；目录集合不返回根节点；顶层目录的 `parent_id` 对外映射为 `null`。这是破坏性 API 调整，但与“根目录对用户透明”一致。
4. **【自主设计】目录名称去除首尾空白，长度为 1～200；大小写敏感。** 同级唯一在规范化后比较；替代方案是大小写不敏感，但 SQLite 默认二进制比较更简单且可预测。名称仍是逻辑名称，不把 `/` 当作文件系统路径解析。
5. **【自主设计】根目录深度为 0，首层用户目录深度为 1。** `max_directory_depth=20` 因而允许最多 20 层用户可见目录；替代计数方式会让透明根目录消耗一层。
6. **【自主设计】移动校验整棵子树高度。** 只有 `新父目录深度 + 1 + 当前子树高度 <= max_directory_depth` 才允许移动，避免仅校验被移动节点而让后代越界。
7. **【自主设计】PATCH 同时支持改名和移动。** 缺省字段保持不变，显式 `parent_id: null` 移到根目录；修改为当前值按幂等成功处理。
8. **【自主设计】根目录和跨 Board 目录统一按 `DIRECTORY_NOT_FOUND` 处理。** 不泄露不可操作的根目录和其他 Board 资源；替代方案 409 会暴露资源存在性。
9. **【自主设计】树构建由 Directory service 完成。** Repository 返回稳定的扁平领域模型列表，service 校验结构并构建树；当前查询不复杂到需要独立 Query Service，未来加入 Item 投影时再评估。
10. **【自主设计】Directory 建立 Board 内部垂直子模块。** service、API、错误、Repository 端口和 SQLite 实现放入 `board/directory/`；领域模型放在 `models/board/directory.py`。Board 根目录创建仍由 BoardService 编排，避免重复创建入口。
11. **【自主设计】SQLite 保留现有列名。** 数据库列 `directory_id/directory_name/parent_directory_id` 作为 adapter 内部细节继续使用，映射到 Spec 领域字段 `dir_id/dir_name/parent_id`，避免无收益的列重命名迁移。
12. **【自主设计】同级唯一由数据库部分唯一索引兜底。** 对非根目录建立 `(board_id, parent_directory_id, directory_name)` 唯一索引；service 先产生领域错误，数据库约束处理并发竞争。
13. **【自主设计】Item 未实现期间，递归删除只处理目录记录。** 未来 Item 进入前必须重新同步 Plan，把 Item/Blob 清理加入同一删除用例；本次不创建占位表或假接口。

## 7. 目标模块与数据调整

```text
src/underrevision/
├── board/
│   ├── directory/
│   │   ├── service.py
│   │   ├── errors.py
│   │   ├── api/
│   │   │   ├── routes.py
│   │   │   ├── schemas.py
│   │   │   └── errors.py
│   │   ├── ports/repository.py
│   │   └── persistence/sqlite/repository.py
│   ├── ports/unit_of_work.py
│   └── persistence/sqlite/
│       ├── schema.py
│       └── unit_of_work.py
└── models/board/
    ├── board.py
    └── directory.py
```

- `Directory` 从 `models/board/board.py` 迁到 `models/board/directory.py`，字段改为 Spec 名称；不保留重复模型。
- `BoardUnitOfWork` 增加 `directories: DirectoryRepository`，SQLite UoW 在同一连接上创建 Board 与 Directory Repository。
- `DirectoryService` 只依赖领域模型、端口、固定用户和事件端口，不依赖 FastAPI、SQLite 或应用装配。
- `app.py` 装配 `DirectoryService`、注册 Directory router 和错误处理器。
- `AppConfig` 增加 `max_directory_depth`；缺少 `board_config` 或该值时使用 20，非法类型、布尔值或小于 1 时启动失败。

### 7.1 SQLite 调整

1. 保留现有 `directories` 表和列名，不重建表。
2. 创建同级名称唯一索引；若现有数据已经违反同级唯一约束，初始化明确失败且不删除或合并数据。
3. 幂等迁移所有根目录名称为 `~/`，修正当前 `/` 数据；迁移不改变根目录 ID、父关系或 Board API 主体数据。
4. Repository 的写操作都带 `board_id`/当前用户可见性校验；跨 Board 目录按不存在返回。
5. 递归删除使用现有自引用外键 `ON DELETE CASCADE`，并在测试中确认 SQLite 外键确实启用。

## 8. 分步骤实施与验证

### 步骤 1：编码前复核与行为基线

- 复核本 Plan Spec 路径集合与摘要；不一致则停止并回到 Plan 同步。
- 运行现有完整测试，记录 Board CRUD、日志和架构测试基线。
- 保护工程师当前 Spec 与无关 `.DS_Store` 改动，不纳入 Task。

验证：基线一致；现有测试结果已记录；未修改 Spec。

### 步骤 2：对齐模型、配置与根目录不变量

- 建立 `models/board/directory.py` 并迁移 `Directory` 字段；更新 Board 创建和持久化映射。
- Board 创建时使用 `~/` 作为根目录名称。
- 增加 `board_config.max_directory_depth` 解析与默认值测试。
- 加入根目录名称幂等迁移和同级唯一索引初始化。
- 从 Board API 响应移除 `root_directory_id`，保留内部 `BoardRecord` 所需信息。

验证：新旧数据库根目录均满足 Spec；非法配置失败；Board 创建/查询 API 不暴露根目录；唯一索引不会静默改数据。

### 步骤 3：建立 Directory 端口与 SQLite Repository

- 定义新增、读取、全量读取、原子更新、后代检查和递归删除所需的最小 Repository 接口。
- SQLite 实现只负责 SQL、行映射和稳定排序，不包含名称、深度、防环等业务判断。
- 扩展 Unit of Work，使 Board 与 Directory Repository 共享一个 SQLite 事务。

验证：Repository CRUD、同级唯一、跨 Board 过滤、提交和回滚测试通过。

### 步骤 4：实现 DirectoryService 领域规则

- 实现名称规范化、Board/父目录验证、默认根目录、同级唯一、根目录保护、深度计算、防环和子树移动校验。
- 每个写用例在同一 UoW 内完成读取、校验、写入和显式提交。
- 查询整树时校验数据只有一个根、没有孤儿或环；异常数据返回内部错误并记录事件，不向调用方返回部分树。

验证：正常闭环及名称冲突、跨 Board、防环、深度边界、根目录、回滚、异常树全部覆盖。

### 步骤 5：实现 API、错误合同与事件日志

- 实现第 5 节五个端点、DTO 和异常映射；请求禁止额外字段。
- Board 路由移除根目录 ID；Directory DTO 屏蔽实际根目录 parent ID。
- 在 API、service、SQLite adapter 和失败边界记录 `directory.*` 稳定事件，复用同一 trace 与当前用户。

验证：201/200/204 和 404/409/422/500 响应、统一错误信封、trace 连续性、事件字段和根目录隐藏均符合 Plan。

### 步骤 6：回归与最终验收

- 运行完整测试和架构依赖测试。
- 使用临时数据库完成：建 Board → 建多层目录 → 改名 → 移动子树 → 查树 → 递归删除 → 删除空 Board。
- 验证最大深度默认值与自定义值；验证移动后子树深度上限。
- 验证应用重启后目录树、唯一约束和根目录迁移结果稳定。
- 再次复核 Spec 基线。

验证命令：`uv run pytest -q`。最终不得修改真实业务 `.data/underrevision.db`，验收使用临时目录。

## 9. Spec 追踪

| Spec 要求 | 实现落点 | 验收项 |
|---|---|---|
| 每个 Board 有根目录 | BoardService + schema | 创建时唯一根目录，名称为 `~/` |
| 根目录透明且不可操作 | service + API DTO | 不返回根信息，根 ID 操作按 404 |
| 目录属于唯一 Board | 模型、外键、service | 路径 Board 与父子归属一致 |
| 默认放在根目录 | create service | 缺省/空 parent 创建为顶层目录 |
| 同级名称不可重复 | service + 唯一索引 | 创建、改名、移动冲突均为 409 |
| 可改名和移动 | PATCH service | 单项或组合修改原子完成 |
| 不可移动到子孙 | service 图校验 | 自身/后代目标被拒绝且回滚 |
| 最大深度默认 20 | config + service | 创建和整棵子树移动均受限 |
| 按目录树查询 | service + Tree DTO | 根隐藏、空树、嵌套和稳定排序 |
| 删除目录及后代 | service + SQLite 外键 | 非根目录递归删除、根目录拒绝 |
| 操作具备事务性 | BoardUnitOfWork | 任一异常不留下部分更新 |
| Repository 不含业务逻辑 | ports/adapter/service 边界 | 规则只在 service，SQL 只在 adapter |
| 每一步记录日志 | 现有 EventLogger | 同 trace、用户、北京时间、模型和错误码 |

## 10. 风险、破坏性变化与回退

- **Board API 破坏性变化：** `root_directory_id` 将被移除。通过目录默认父级和根透明设计替代；前端若已依赖该字段，需要在编码前报告并回到 Plan 调整兼容策略。
- **领域模型 import 变化：** `Directory` 移到独立模型文件且字段改名。仓库内引用一次性更新，不保留重复定义；若发现仓库外 Python 消费者，停止并补充兼容方案。
- **现有数据迁移风险：** 根目录名称会由 `/` 改为 `~/`；迁移只更新根目录名称且幂等。回退代码前应先评估旧代码对 `/` 的依赖，不自动把数据改回错误值。
- **唯一索引风险：** 手工写入的历史同级重名会阻止初始化。系统必须明确报告冲突，不得擅自重命名或删除目录。
- **递归删除风险：** 当前只存在目录，因此 SQLite 级联足够；Item 落地后本结论立即失效，必须重新设计 Item/Blob 删除编排。
- **深度计算风险：** 移动子树时只检查目标节点会遗漏后代；实现必须按整棵子树高度计算并覆盖边界测试。
- **并发竞争风险：** service 预检查后仍可能发生同名竞争；数据库唯一索引作为最终保护，并映射为稳定 409。
- **回退方式：** Directory 新模块、UoW 扩展、API 注册和索引可按 Task 批次反向撤销；不使用破坏性 Git 命令，不删除用户目录数据。

## 11. 待工程师审核

- 本 Plan 没有待补充的阻塞性 Spec 问题。
- 请重点审核第 5 节 API、第 6 节全部自主设计项，以及移除 `root_directory_id` 的破坏性变化。
- 明确批准后，才可移交 `dev-by-spec-coding`；本条请求本身不等于批准编码。

## 12. 审核记录

- 2026-09-22：根据新增 `specs/board/spec.directory.md` 和 `Directory` 模型，将旧 Item 可行性 Plan 收窄并重构为 Directory-only 可执行 Plan。
- 2026-09-22：用户授权 Directory API 自主设计；所有未被 Spec 明确约束的接口和行为均在第 6 节标记为 `【自主设计】`。
- 当前审核状态：**待审核，未获得编码批准。**
