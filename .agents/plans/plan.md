<!-- SPEC_BASELINE_START -->
# Spec 基线

- 同步时间：2026-09-22T11:55:12+08:00
- 状态：待工程师审核

| Spec 路径 | SHA-256 |
|---|---|
| `specs/spec.md` | `81e78166e36dbbf8afc6384b7dcedff4d5ff272c6a26a0058468c80bd32dcc59` |
| `specs/auth/spec.md` | `954486d1e931a4a1906ac3eb55e9df331a48ff97d6004bda29acbef7eccbc39e` |
| `specs/board/spec.md` | `c0fd3f4fa13873ca25bd5e79a22522c01b981fc1da7ca6063489ff1dd4d1a7ba` |
| `specs/board/spec.models.md` | `82d162fbd2e07c886117c01ff3f5b46ff6d010f17f9447875416385645123896` |
| `specs/persistence/db/spec.md` | `f590096d8fbf5e821f172421c8d7d1dd362e3bf605caba6865b5761a1f688894` |
| `specs/persistence/repository/spec.md` | `b3e565e32683032927f14618b8853fbfcf236c84602affd75b1f718da6ebfe84` |
<!-- SPEC_BASELINE_END -->

# Board 级增删改查 Plan

## 1. 当前结论与状态

- **可行性：可实现。** 当前 Spec 已明确 Board 的创建、删除、全量展示和名称修改要求，并给出 Board 模型、SQLite、Repository 分层和 MVP 用户边界。
- **实现现状：尚无业务代码。** 当前入口只输出 Hello World，因此本批次需要建立最小后端骨架、数据库层、领域服务、HTTP API 和测试。
- **当前状态：待工程师审核，禁止编码。** 工程师明确批准当前 Plan 后，才移交 `dev-by-spec-coding`。
- 2026-09-22 新增的运行模式、数据根目录和数据库 YAML 配置约束已同步；同步前的 Plan 基线与审批（若有）不再有效。

## 2. 本次范围

### 2.1 目标

1. 创建 Board，并在同一数据库事务中创建唯一根目录。
2. 查询当前 MVP 用户创建的全部 Board。
3. 按 Board ID 查询单个 Board。
4. 修改 Board 名称，不允许修改 ID 或创建人。
5. 删除当前为空的 Board，并在同一事务中删除其根目录。
6. 提供稳定的 HTTP JSON API、统一错误响应和持久化后的可重复读取能力。

### 2.2 非目标

- 不实现前端页面；`UnderRevision_web` 是独立项目，需要独立 Plan 和审核。
- 不实现文件上传、Item、知识、产物、对象存储或 Agent 任务。
- 不实现普通目录的创建、修改、查询或删除，只维护 Board 的根目录。
- 不实现登录、鉴权、用户表或用户切换，固定使用 `dev_user/dev123456`。
- 不实现分页、搜索、排序参数、批量删除、软删除、回收站和恢复。
- 不实现包含 Item、知识、产物或额外目录的非空 Board 的级联清理。

## 3. Spec 冲突与缺口检查

### 3.1 冲突结论

- 未发现适用 Spec 之间的语义冲突。
- 根规范与数据库规范均要求当前使用 SQLite。
- Board Spec 要求创建、删除、展示全部 Board 和修改名称；Board 模型提供完成这些操作所需的 `board_id`、`board_name`、`creator_id`。
- 固定 MVP 用户与 Board 的 `creator_id` 字段一致，不需要用户表。
- Repository 只处理持久化，业务校验、根目录事务和删除规则由 service 编排，符合职责边界。
- 根规范定义 `RUNNING_MODE` 与 `DATA_ROOT`，数据库规范在其下定义 `db_config`；本地模式强制回退 SQLite，二者能够同时满足。

### 3.2 未约束事项

Spec 未规定 HTTP 框架、URL、请求响应结构、Directory 模型、ID 格式、名称长度、重复名称、列表顺序、删除非空 Board 的行为、错误格式、YAML 配置文件路径、SQLite 相对路径越界行为和配置错误处理。第 6 节使用 `【自主设计】` 标记范围最小且可逆的选择。

## 4. 领域与持久化设计

### 4.1 领域对象

- `Board` 严格保留 `board_id`、`board_name`、`creator_id` 三个业务字段。
- `Directory` 只作为创建和删除 Board 所需的内部实体：包含目录 ID、Board ID、父目录 ID、名称和创建人。
- API 可以返回 `root_directory_id`，但不得把它写回 `Board` 领域模型或开放目录管理能力。

### 4.2 SQLite schema

- `boards(board_id, board_name, creator_id, created_at, updated_at)`。
- `directories(directory_id, board_id, parent_directory_id, directory_name, creator_id, created_at)`。
- `directories.board_id` 外键指向 Board；根目录的 `parent_directory_id` 为 `NULL`。
- 使用部分唯一索引保证每个 Board 最多一个根目录。
- SQLite 每个连接启用 foreign keys，并设置有限的 busy timeout；写操作使用显式事务。
- 时间字段只用于稳定排序和诊断，不进入当前 Board 领域模型。

### 4.3 Repository 与事务

- `BoardRepository` 负责 Board 和根目录的数据读写与封装，不包含名称校验、权限判断或删除策略。
- Board service 负责固定用户边界、输入校验、ID 生成和事务编排。
- 创建操作在一个事务内插入 Board 与根目录，任一步失败则整体回滚。
- 删除操作在一个事务内确认 Board 可删除、删除根目录、删除 Board，任一步失败则整体回滚。

### 4.4 配置加载

- 项目根目录的 `config.yaml` 作为当前固定配置文件，包含 `db_config.provider` 与 `db_config.sqlite.path`。
- `RUNNING_MODE` 缺省为 `local`；当前只接受 `local`，其他值在启动阶段报错。
- `DATA_ROOT` 缺省为项目根目录下的 `.data/`；相对值以项目根目录解析，最终使用规范化绝对路径。
- `RUNNING_MODE=local` 时，无论 YAML 中 provider 是否缺失或填写其他值，运行时数据库 provider 都回退为 `sqlite`。
- `db_config.sqlite.path` 必须是相对 `{DATA_ROOT}` 的非空路径；绝对路径或规范化后逃逸 `{DATA_ROOT}` 的路径在启动阶段报错。
- SQLite 文件的最终路径为 `{DATA_ROOT}/db_config.sqlite.path`；应用负责创建不存在的数据根目录和数据库父目录。
- 配置文件缺失、YAML 无法解析、SQLite path 缺失或类型错误时启动失败，不静默换用未声明的数据库文件。

## 5. HTTP API 合同

### 5.1 创建 Board

- `POST /api/v1/boards`
- 请求：`{"board_name":"..."}`。
- 成功：`201 Created`，返回 Board 字段及 `root_directory_id`。
- 名称不合法：`422 Unprocessable Entity`。

### 5.2 查询全部 Board

- `GET /api/v1/boards`
- 成功：`200 OK`，返回 `{"items":[...],"total":数量}`。
- 没有 Board 时返回空数组和 `total=0`，不返回 `404`。

### 5.3 查询单个 Board

- `GET /api/v1/boards/{board_id}`
- 成功：`200 OK`，返回 Board 字段及 `root_directory_id`。
- Board 不存在或不属于当前 MVP 用户：`404 Not Found`。

### 5.4 修改 Board 名称

- `PATCH /api/v1/boards/{board_id}`
- 请求：`{"board_name":"..."}`，不接受其他可修改字段。
- 成功：`200 OK`，返回修改后的 Board。
- 名称不合法：`422 Unprocessable Entity`；Board 不存在：`404 Not Found`。

### 5.5 删除 Board

- `DELETE /api/v1/boards/{board_id}`
- 成功：`204 No Content`。
- Board 不存在：`404 Not Found`。
- Board 除根目录外已经包含其他目录或业务内容：`409 Conflict`，不得部分删除。

### 5.6 错误响应

- 业务错误统一为 `{"error":{"code":"稳定错误码","message":"可读信息"}}`。
- 不向调用方返回堆栈、SQL、本机路径或内部异常文本。
- 预期错误码至少包括 `BOARD_NOT_FOUND`、`BOARD_NOT_EMPTY` 和 `INVALID_BOARD_NAME`。

## 6. 自主设计项

1. **【自主设计】HTTP 技术栈使用 FastAPI + Uvicorn。** 理由：适合当前 Python 服务，DTO、校验和 OpenAPI 成本低。路由层与业务层隔离，未来可替换框架。
2. **【自主设计】使用 UUID4 字符串生成 Board 和根目录 ID。** 理由：符合字符串唯一编号要求且不依赖数据库自增；ID 生成器可替换。
3. **【自主设计】根目录名固定为 `/`，父目录 ID 为 `NULL`。** 理由：以最小内部模型满足“每个 Board 最初都有根目录”，不提前开放目录能力。
4. **【自主设计】Board 名称 trim 后长度为 1 至 200 个 Unicode 字符。** 理由：拒绝空名称并限制异常输入；长度集中在 DTO/领域校验常量中，可调整。
5. **【自主设计】Board 名称允许重复。** 理由：Spec 未规定唯一性；只依靠不可变 `board_id` 区分，避免擅自增加业务规则。
6. **【自主设计】所有查询和变更都按固定 `creator_id=dev123456` 限定。** 理由：当前虽只有一个用户，仍保持 Board 创建人边界，便于未来接入鉴权。
7. **【自主设计】列表不分页，按 `created_at` 倒序、`board_id` 升序稳定返回。** 理由：直接满足“看到所有 Board”；以后可在不改变当前默认语义的前提下增加分页。
8. **【自主设计】使用 `PATCH` 修改名称。** 理由：当前设置只有名称且属于部分更新；不允许客户端覆盖 Board ID 或创建人。
9. **【自主设计】只允许删除空 Board。** 当前“空”定义为除唯一根目录外没有其他目录或业务实体；非空返回 `409`。理由：文件 Blob 和其他聚合尚无清理契约，禁止静默级联能避免不可恢复的数据丢失。未来定义完整删除策略后再扩展。
10. **【自主设计】固定从项目根目录 `config.yaml` 读取 YAML 配置。** 理由：Spec 要求配置文件但未规定路径；固定路径最简单、可审计，未来可增加显式启动参数而不改变配置内容。
11. **【自主设计】列表使用 `items + total` 响应包裹。** 理由：避免顶层数组并为后续分页元数据保留兼容空间；当前仍返回所有 Board。
12. **【自主设计】统一错误信封和稳定错误码。** 理由：便于前端区分 404/409/422，不依赖框架默认错误结构。
13. **【自主设计】CRUD 全部同步执行。** 理由：SQLite 元数据操作短小确定，不属于长时间 Agent 任务，无需引入任务队列。
14. **【自主设计】数据库时间统一存 UTC ISO 8601。** 理由：提供稳定排序和诊断信息；API 当前不承诺暴露时间字段，后续可替换存储格式。
15. **【自主设计】`DATA_ROOT` 相对值以项目根目录解析，SQLite path 必须保持在数据根目录内。** 理由：落实 `{DATA_ROOT}/path` 契约并阻止绝对路径或 `../` 逃逸；若未来需要外置绝对路径，应先修改 Spec。
16. **【自主设计】配置错误采用 fail-fast。** 非 `local` 运行模式、缺失/非法 YAML 或缺失 SQLite path 均阻止启动；只有 local 模式的 provider 按 Spec 回退 SQLite。理由：避免静默写入错误位置，修正配置即可恢复。
17. **【自主设计】使用 PyYAML 的安全加载接口解析配置，并把 PyYAML 声明为直接依赖。** 理由：规范已选择 YAML，安全加载可避免构造任意 Python 对象；解析库封装在配置模块内，可替换。

## 7. 模块边界

- `api`：请求/响应 DTO、路由和异常映射，不承载业务逻辑。
- `board`：Board/Directory 领域模型、异常与 Board service。
- `persistence.db`：`DBBase`、SQLite 连接、事务和 schema 初始化。
- `persistence.repository`：Board Repository 及其 SQLite 实现，只处理数据交互。
- `auth`：固定 MVP 用户的唯一来源。
- `config`/应用装配：读取 `RUNNING_MODE`、`DATA_ROOT` 和 `config.yaml`，解析并校验最终 SQLite 路径，再注入 DB、Repository 和 service。

类和方法按职责拆分，单个方法不超过 140 行；重要事务、删除保护和异常分支使用便于审核的中文注释。

## 8. 实施步骤与验证

### 步骤 1：建立最小工程骨架

- 建立可导入 package、应用入口、配置和依赖声明。
- 提供包含本地 SQLite 默认值的 `config.yaml`，加载环境变量并校验路径边界；将 `.data/` 保持在版本控制之外。
- 验证默认 local 配置可启动；非法运行模式、缺失/非法 YAML、缺失 SQLite path 和越界路径均给出明确启动错误。

### 步骤 2：实现领域模型与接口

- 实现 Board、内部 Directory、领域异常、`DBBase` 与 Board Repository 抽象。
- 验证模型字段、名称校验、固定用户和 UUID 生成边界。

### 步骤 3：实现 SQLite 与 Repository

- 建立 idempotent schema 初始化、连接配置、事务和 Repository CRUD。
- 验证 foreign keys、唯一根目录、创建回滚、稳定列表顺序和不存在记录行为。

### 步骤 4：实现 Board service

- 编排创建、列表、详情、改名和空 Board 删除。
- 验证同名 Board、固定创建人、改名后持久化、非空删除保护和删除整体回滚。

### 步骤 5：实现 HTTP API

- 实现五个端点、DTO、依赖注入和统一错误映射。
- 验证 200、201、204、404、409、422 响应及错误信封，确保不暴露内部异常。

### 步骤 6：集成验收与文档

- 使用临时 SQLite 文件完成 API 集成测试，确保进程重启后数据仍可读取。
- 运行完整测试和项目格式/静态检查；README 补充启动及五个接口的可复制调用示例。

## 9. Spec 追踪

| Spec 要求 | 实现策略 | 验收行为 |
|---|---|---|
| Board 是项目边界 | Board service + Board Repository | 所有读取和变更以 board_id/creator_id 定位 |
| 每个 Board 有根目录 | 创建事务内同步建立唯一根目录 | 成功时二者同时存在；失败时均不存在 |
| 创建和删除 Board | POST/DELETE + service 事务 | 创建可读回；空 Board 可完整删除 |
| 主界面看到全部 Board | GET 列表，不分页 | 返回当前用户所有 Board，空集合为 200 |
| 目前只修改名称 | PATCH 只接受 board_name | ID 和 creator_id 不可修改 |
| Board 领域模型 | 三个业务字段保持一致 | API/Repository 映射不丢失字段 |
| 当前使用 SQLite | `DBBase` + SQLite 实现 | Repository 不依赖全局裸连接 |
| `RUNNING_MODE=local` 回退 SQLite | 配置装配覆盖 YAML provider | provider 缺失或非 sqlite 时仍选择 SQLite |
| `DATA_ROOT` 和 SQLite path | 规范化 `{DATA_ROOT}/db_config.sqlite.path` | 默认落在项目 `.data/`，越界路径启动失败 |
| Repository 无业务逻辑 | service 校验和控制事务 | 删除规则不进入 Repository |
| MVP 固定用户 | auth 模块集中提供 dev123456 | 所有 CRUD 均限定该 creator_id |
| 代码与注释规范 | 小职责方法和关键中文注释 | 代码审查无超长方法或隐蔽分支 |

## 10. 风险、破坏性变化与回退

- **删除风险**：删除是不可恢复操作，因此只允许空 Board；非空时失败且不产生部分删除。
- **并发风险**：SQLite 写并发有限；事务、busy timeout 和短事务降低锁冲突，但不把 SQLite 描述为高并发方案。
- **Schema 演进风险**：当前只建立 Board/根目录所需表；未来 Item 等外键必须默认阻止无清理契约的 Board 删除。
- **配置路径风险**：环境变量和 YAML 共同决定数据库位置；启动时记录已解析的 provider 与数据库路径，但不得记录敏感配置值，并禁止路径逃逸 `DATA_ROOT`。
- **现有 Spec 未提交**：批准只绑定本 Plan 顶部摘要；编码前任一摘要变化都必须停止并重新同步。
- **依赖变更**：审核通过后会新增 Web/API 和测试依赖并更新锁文件。
- **回退**：新增代码可整体回退；删除接口投入实际数据使用后，回退前必须备份 SQLite 文件。代码回退不能恢复已删除数据。

## 11. 待工程师审核的关键选择

以下默认选择需随 Plan 一并确认：

1. 本批次只实现后端 Board CRUD，不实现前端和文件上传。
2. 删除只允许空 Board；非空返回 `409`，不做级联清理。
3. Board 名允许重复，trim 后长度为 1 至 200。
4. 列表返回全部数据，采用 `items + total` 信封和稳定排序。
5. 使用 FastAPI、UUID4、SQLite 和统一错误格式。
6. 固定读取项目根目录 `config.yaml`；`RUNNING_MODE` 默认且只支持 `local`，`DATA_ROOT` 默认项目 `.data/`，SQLite path 必须位于该目录内，非法配置阻止启动。

## 12. 审核记录

- 2026-09-22：根据新增的 Board CRUD Spec 重写 Plan，未获得编码批准。
- 2026-09-22：同步环境变量与 YAML 数据库配置约束，状态为**待审核**；同步前审批（若有）失效。
