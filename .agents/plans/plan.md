<!-- SPEC_BASELINE_START -->
# Spec 基线

- 同步时间：2026-09-22T16:31:31+08:00
- 状态：已完成

| Spec 路径 | SHA-256 |
|---|---|
| `specs/spec.md` | `d06db085f1604c65f49d8278a745b824e148cb558b4809b0adf1b31374596b1a` |
| `specs/auth/spec.md` | `954486d1e931a4a1906ac3eb55e9df331a48ff97d6004bda29acbef7eccbc39e` |
| `specs/board/spec.md` | `c0fd3f4fa13873ca25bd5e79a22522c01b981fc1da7ca6063489ff1dd4d1a7ba` |
| `specs/board/spec.models.md` | `82d162fbd2e07c886117c01ff3f5b46ff6d010f17f9447875416385645123896` |
| `specs/board/file/spec.md` | `86bd1c3f941a400ef6b3d62323047e1e00c6390c37a67c23a3cc884b65c49997` |
| `specs/board/file/spec.models.md` | `7d2191b1309fd0c576b9eca6ab7d58235f75ec65c6e00639f6c58af2c09920fd` |
| `specs/persistence/db/spec.md` | `f590096d8fbf5e821f172421c8d7d1dd362e3bf605caba6865b5761a1f688894` |
| `specs/persistence/object-storage/spec.md` | `99110f6cf24a9c98279cec7400ccf548fe94435db1bd5605cc369061cd858b0d` |
| `specs/persistence/repository/spec.md` | `b3e565e32683032927f14618b8853fbfcf236c84602affd75b1f718da6ebfe84` |
<!-- SPEC_BASELINE_END -->

# 后端模块化结构修正 Plan

## 1. 当前结论与状态

- **可执行性：可执行。** 当前适用 Spec 对模块化、领域模型归属、公共持久化接口与业务 Repository 职责的要求可以同时满足，未发现语义冲突。
- **实现现状：Board CRUD 已存在。** 当前仓库已经实现 Board API、service、SQLite Repository、配置和测试；旧 Plan 中“尚无业务代码”的判断已经过期，不能继续作为实施依据。
- **本次性质：结构重构。** 只修正代码所有权、目录、文件拆分和导入关系，不重新设计 Board CRUD，不扩展文件、知识、对象存储或用户系统。
- **扩展目标：建立可验证的模块边界。** 当前不实现 File、Knowledge 或对象存储，但目录和依赖规则必须允许它们后续进入而不污染公共层或现有 Board core。
- **新增规范：结构化事件日志。** 每条业务链路需要生成并传递 trace ID，关键步骤必须记录用户、北京时间毫秒时间戳、稳定事件代码、领域模型和可选错误码。
- **当前状态：待工程师审核，禁止编码。** 工程师明确批准本 Plan 后，才移交 `dev-by-spec-coding` 复核基线、生成新 Task 批次并实施。
- 根 Spec 的模块化与 `models` 约束已经改变，旧 Plan 基线及其审批（若有）全部失效。

## 2. 本次范围

### 2.1 目标

1. 让每段现有代码只有一个清晰的模块所有者，消除 Board 逻辑散落在顶层 `api`、`persistence`、`auth.py` 和 `board/models.py` 的情况。
2. 把跨模块传递的领域模型统一迁入 `underrevision.models`，并按业务职责拆分。
3. 让公共 `underrevision.persistence` 只保留跨业务的数据库接口；Board 专属 Repository 与 Unit of Work 接口归 Board 端口层，SQLite 具体实现归 Board 的 SQLite 适配子模块。
4. 把 Board 的 HTTP 路由、DTO 和领域异常映射收拢到 Board 模块。
5. 保持现有 HTTP 合同、业务行为、SQLite schema、配置格式、数据文件和测试语义不变。
6. 让测试目录与源码模块对应，便于后续按模块扩展和定位失败。
7. 建立不依赖第三方库的架构边界测试，防止后续模块通过越界 import 重新形成耦合。
8. 为 File、Knowledge、对象存储等后续模块规定数据所有权、跨模块调用、事务与 schema 演进规则，但不预建空模块或猜测未定义接口。
9. 为当前 Board CRUD 建立结构化事件日志和 trace 传播，并让未来模块复用同一日志端口而不依赖具体输出实现。

### 2.2 非目标

- 不修改 `specs/`。
- 不新增或删除 Board API，不改变 URL、HTTP 状态码、请求/响应 JSON、错误码或固定 MVP 用户。
- 不改变 Board 名称校验、列表顺序、空 Board 删除保护、事务提交/回滚或根目录规则。
- 不修改 SQLite 表、索引、外键或 `.data/underrevision.db`，不创建数据迁移。
- 不实现 Item、文件管理、知识治理、对象存储、登录鉴权或其他数据库提供者。
- 不定义 Knowledge 的业务接口、表结构、状态机或工作流；当前项目没有 Knowledge Spec，只保留结构扩展槽位。
- 不接入外部日志平台、OpenTelemetry、分布式追踪服务或新增日志依赖；本批次只提供进程内 trace 传播和标准输出 JSON 日志。
- 不新增日志配置项、持久化日志文件或轮转策略；后续若需要长期存储，由部署环境采集标准输出或另行同步 Spec/Plan。
- 不修改 `config.yaml`、依赖或锁文件；本次重构不应引入新依赖。
- 不为旧的项目内部 import 路径保留长期兼容转发层；仓库内调用点一次性迁移。

## 3. 现状问题与迁移边界

### 3.1 已确认的结构问题

| 现状 | 问题 | 修正方向 |
|---|---|---|
| `underrevision/api/routes.py`、`schemas.py` 全部是 Board API | Board 逻辑归属在通用目录 | 迁入 `underrevision/board/api/` |
| `underrevision/api/errors.py` 同时处理 Board 领域错误和应用通用错误 | 模块错误映射与公共 HTTP 处理混合 | Board 映射归 Board；通用校验/未知异常保留公共 API 层 |
| `underrevision/board/models.py` 保存跨层传递的模型 | 与根 Spec 指定的 `models` 包冲突 | 迁入 `underrevision/models/board/board.py` |
| `underrevision/auth.py` 同时定义身份模型和 mock 用户 | 领域模型与认证实现混合，且 auth 不是目录 | 身份模型迁入 `models/auth.py`，mock 身份归 `auth/mock.py` |
| `underrevision/persistence/db.py` 同时含 `DBBase`、`SQLiteDB` 和 Board schema | 公共接口与具体实现、业务 DDL 混合 | 仅保留 `DBBase`；SQLite 连接和 Board DDL 分别归实现模块 |
| `underrevision/persistence/repository.py` 同时含 Board 接口、Board SQL、SQLite Unit of Work | Board 端口、业务聚合和技术实现混在公共文件 | Board 接口归 `board/ports/`；具体 SQLite 代码归 `board/persistence/sqlite/` |
| `underrevision/models/__init__.py` 已创建但尚无实际模型 | 新 Spec 要求尚未落地 | 保留该包入口并迁入真实模型文件 |
| 当前仅未知异常使用普通文本日志 | 缺少 trace、用户、北京时间、事件代码和领域模型字段 | 新增公共事件日志端口、JSON 实现与链路上下文 |

### 3.2 扩展约束的已知缺口

- File Spec 已规定确定性文件管理、`FileManageContext`、操作枚举以及可调用 Knowledge 治理能力，但未定义调用接口、错误合同、事务边界和持久化表。
- Object Storage Spec 已规定 Blob 与数据库记录分离、公共 `ObjectStorageBase` 和本地目录 provider，但当前没有实现。
- `specs/board/knowledge/` 当前没有规范文件，因此本 Plan 不得替它决定模型、接口或存储；后续实现前必须先按当时 Spec 单独同步 Plan。
- 以上缺口不阻塞当前 Board 结构重构；本 Plan 只规定不会与未来设计冲突的模块所有权和禁止依赖。

### 3.3 必须保持的行为基线

- 五个 Board CRUD 端点及其当前成功、404、409、422、500 行为保持不变。
- `Board` 仍只有 `board_id`、`board_name`、`creator_id` 三个 Spec 字段；`Directory` 和 `BoardRecord` 继续作为当前内部模型，不扩展业务含义。
- 固定身份仍为 `dev_user/dev123456`。
- Board 与根目录创建、改名、空 Board 删除仍由 service 控制事务。
- SQLite 连接仍启用外键、busy timeout 和显式事务；现有 schema SQL 逐字保持等价。
- 环境变量、YAML 解析和路径安全逻辑不因目录迁移改变。
- 新增日志不得改变 API 响应、事务提交/回滚结果或领域模型字段。

## 4. 目标模块结构

目标结构只列出本次需要移动或新增的目录；`app.py`、`config.py` 和 `src/main.py` 继续作为薄的应用装配、配置与启动入口。

```text
src/underrevision/
├── api/
│   ├── errors.py                 # 仅公共请求校验、未知异常和错误信封
│   └── trace.py                  # HTTP 链路 trace 上下文
├── auth/
│   ├── __init__.py
│   └── mock.py                   # DEV_USER mock 实现
├── board/
│   ├── api/
│   │   ├── __init__.py
│   │   ├── errors.py             # Board 领域异常到 HTTP 的映射
│   │   ├── routes.py
│   │   └── schemas.py
│   ├── ports/
│   │   ├── __init__.py
│   │   ├── repository.py         # BoardRepository 接口
│   │   └── unit_of_work.py       # BoardUnitOfWork 接口
│   ├── persistence/
│   │   ├── __init__.py
│   │   └── sqlite/
│   │       ├── __init__.py
│   │       ├── repository.py     # SQLiteBoardRepository
│   │       ├── schema.py         # SQLite boards/directories DDL
│   │       └── unit_of_work.py   # SQLiteUnitOfWork
│   ├── errors.py
│   └── service.py
├── database/
│   ├── __init__.py
│   └── sqlite.py                 # SQLiteDB 具体连接适配，不包含业务 DDL
├── models/
│   ├── __init__.py
│   ├── auth.py                   # UserIdentity
│   └── board/
│       ├── __init__.py
│       └── board.py              # Board、Directory、BoardRecord
├── observability/
│   ├── __init__.py
│   ├── context.py                # ContextVar trace 生命周期
│   ├── ports.py                  # EventLogger 公共端口
│   └── json_logger.py            # 标准库 JSON Lines 实现
└── persistence/
    ├── __init__.py
    └── db.py                     # provider-neutral 的 DBBase/连接事务接口
```

所有 `__init__.py` 只声明包用途或暴露稳定的最小入口，不复制实现，也不建立双向依赖。依赖方向固定为：

```text
models <- board/ports <- board/service <- board/api
             ^               ^
             |               |
      board/persistence/sqlite
             |
persistence/db <- database/sqlite
             \_____ app.py 统一装配 _____/
```

- `board/service` 只依赖 `models`、`board/ports`、`observability/ports` 和领域错误，不依赖 SQLite、FastAPI 或应用装配。
- `board/persistence/sqlite` 实现 Board 端口，并通过公共数据库契约使用连接与事务；SQLite 方言、DDL 和行映射只存在于该子模块。
- `database/sqlite` 实现公共 `DBBase`，不导入 Board；`app.py` 是唯一同时引用端口和具体实现的装配点。
- 业务模块可以依赖 `observability/ports` 和 trace 上下文，但不得实例化 `json_logger`；具体日志实现同样只由 `app.py` 装配。

## 5. 事件记录设计

### 5.1 事件字段与格式

- 每条事件输出为单行 JSON，字段固定为 `trace_id`、`user_id`、`timestamp`、`event_code`、`domain_model`，异常事件额外包含 `error_code`。
- `trace_id` 使用 UUID4 字符串，在 HTTP 请求入口创建并写入 `ContextVar`；同一请求的 API、service、Repository 与错误处理共享同一值，请求结束后必须恢复上下文，避免并发串线。
- `timestamp` 使用固定 UTC+08:00 时区并输出 ISO 8601 毫秒精度，满足北京时间要求，不依赖系统本地时区。
- `event_code` 使用稳定的小写点分命名，例如 `board.create.started`、`board.create.succeeded`、`board.create.failed`；显示文本不得作为事件代码。
- `domain_model` 必须是可 JSON 序列化的对象或数组。dataclass、Enum、列表和字典通过一个集中序列化器转换；当前 Board 字段完整记录，未来敏感字段按显式规则脱敏。

### 5.2 记录边界

- “每一步操作”按可审核的边界步骤解释为：请求进入、业务用例开始、持久化动作完成、业务用例成功或失败、HTTP 响应完成；不得把循环内部或无业务意义的每行代码都变成事件。
- 当前五个 Board CRUD 用例至少记录 started、persistence succeeded、succeeded/failed；请求校验、领域错误和未知异常必须记录带错误码的失败事件。
- 列表和查询事件记录返回的领域模型值；空结果记录空数组，不以字符串替代 JSON。
- 没有用户触发的启动或基础设施事件若需要记录，使用保留用户 ID `system`；当前 Board 请求继续使用 `dev123456`。

### 5.3 日志端口、输出与失败策略

- `EventLogger` 是公共端口，业务代码通过依赖注入调用；`JsonEventLogger` 使用 Python 标准库 logging 向标准输出写 JSON Lines，测试使用内存实现。
- 领域错误复用现有稳定错误码；未知异常使用 `INTERNAL_ERROR`，请求结构错误使用 `INVALID_REQUEST`。日志可记录异常类别，但不得写入 API 响应或领域模型字段。
- 日志序列化失败时，用包含模型类型和 `serialization_error` 标志的最小对象替代原模型，并向标准错误输出兜底事件；日志故障不得提交或回滚业务事务，也不得改变 API 结果。
- 日志不得记录数据库连接、SQL、本机敏感路径、堆栈中的秘密或未来认证凭据；未知异常堆栈仍由内部 logger 记录，但结构化事件只使用稳定错误码。

### 5.4 验收

- 同一 HTTP 请求内的事件 trace ID 相同，不同请求不同；并发请求上下文不串线。
- 每条事件均包含规定字段，时间为 `+08:00` 且精确到毫秒；成功事件无 `error_code`，异常事件具有稳定错误码。
- Board、BoardRecord、列表和空结果均能转换为真实 JSON 值；日志输出自身可被逐行 `json.loads`。
- 日志实现可由内存 fake 替换，Board service 和 Repository 不依赖标准库 logger 的全局实例。

## 6. 后续模块扩展规则

本节是架构边界，不代表本批次创建 File、Knowledge 或对象存储代码。

### 6.1 模块模板与提升条件

- File、Knowledge 当前语义都受 Board 边界约束，后续默认作为 `board/file/`、`board/knowledge/` 子模块进入；每个子模块可以拥有自己的 `api/`、`ports/`、service 和 `persistence/<provider>/`。
- 领域模型继续集中在 `models/board/`，按业务职责新增 `item.py`、`file.py`、`knowledge.py` 等文件；不得把 HTTP DTO、数据库行、配置或 Repository 内部结构放进 `models`。
- 只有未来 Spec 明确某模块可脱离 Board、具有独立生命周期或被多个顶层领域共同使用时，才将其提升为顶层模块；不得仅因目录变大就移动边界。
- 不预建未实现模块的空目录、接口或占位类，避免旧假设固化；每个模块在进入实现前按当时 Spec 单独审核。

### 6.2 数据所有权与跨模块协作

- 当前 Board core 独占 `boards`、`directories` 表的写入；`database` 与公共 `persistence` 不拥有任何业务表。
- 后续每个模块的 Plan 必须列出其领域模型、表、对象前缀和写入所有者；一份业务数据只能有一个写入模块，其他模块不得直接写表或复用其具体 Repository。
- 跨模块调用只允许通过公开 service/facade、调用方定义的 port 或 `models` 中稳定领域模型进行；禁止导入其他模块的 `persistence/<provider>`、私有 helper 或数据库行类型。
- File 调用 Knowledge 时，具体方式只能是 File 定义的出站 port，或 Board 级 workflow 同时编排两个公开 service；在 Knowledge Spec 出现前不决定其方法签名。
- 跨模块复杂读取使用独立 Query Service/read model；它可以组合只读数据，但不得绕过所属模块执行写操作。

### 6.3 事务、对象存储与 schema 演进

- Unit of Work 默认归拥有业务不变量的模块，不建立暴露全部 Repository 的全局 Unit of Work；只有 Spec 明确要求跨模块数据库原子性时，才在相应 workflow 定义专用事务端口。
- 数据库与对象存储无法共享本地事务。后续 File 实现必须通过幂等、状态记录、失败补偿和孤儿对象清理处理双写，不得用一个全局 UoW 假装跨存储原子提交。
- 公共 `persistence` 在对象存储实现时只新增 `ObjectStorageBase` 接口；本地目录等具体 provider 放入独立 `object_storage/<provider>.py`，业务模块只依赖公共接口。
- 当前 Board schema 保持幂等初始化。后续首次出现已有数据上的非幂等 schema 演进时，相关模块必须引入自有版本化 migration；不得继续用 `CREATE TABLE IF NOT EXISTS` 掩盖升级。

### 6.4 自动化依赖边界

新增 `tests/test_architecture.py`，使用 Python 标准库 `ast` 检查 import，不增加依赖。至少禁止：

- `models` 导入 API、service、ports、persistence、database 或具体框架。
- `board/ports` 导入 Board service/API、SQLite、database 或具体实现。
- `board/service.py` 导入 FastAPI、`sqlite3`、`board/persistence` 或 `database`。
- 公共 `persistence` 导入 Board、具体 database provider 或 HTTP 类型。
- `database` 导入 Board/File/Knowledge。
- 任一业务模块导入另一个模块的具体 persistence；具体 adapter 可以实现本模块端口，但只有 `app.py` 可以选择 provider、实例化实现并把它绑定到业务端口。
- 业务模块导入 `observability/json_logger.py`；它们只能依赖 `observability/ports.py` 和 `context.py`。

## 7. 自主设计项

1. **【自主设计】Board 专属端口归 `board/ports/`。** `BoardRepository` 与 `BoardUnitOfWork` 是 Board service 的需求，不属于跨业务公共接口；替代方案是放入顶层 `persistence`，但未来会把 Item、Knowledge 等端口再次堆入公共包。该选择可通过移动端口文件回退。
2. **【自主设计】顶层 `persistence` 只保留 provider-neutral 的数据库契约。** `DBBase` 及最小连接/事务接口不出现 Board、SQLite 或 HTTP 类型，直接落实公共服务只定义公共接口；替代方案是完全取消该包，但会失去数据库规范明确要求的统一 `DBBase`。
3. **【自主设计】SQLite 数据库适配放在 `database/sqlite.py`。** 它实现公共 `DBBase`，不是 Board 独占实现；替代方案 `adapters/sqlite/` 会为当前单一适配器增加不必要层级。未来新增数据库时可扩成 `database/<provider>.py`。
4. **【自主设计】Board 的 SQLite Repository、Unit of Work 和 DDL 放在 `board/persistence/sqlite/`。** Board 所有权和 SQLite 技术边界同时由目录表达；替代方案是直接放在 `board/persistence/`，但新增其他数据库时文件名会失真并容易混放。
5. **【自主设计】Board 领域模型直接建立 `models/board/` 子包。** 当前 `Board`、`Directory`、`BoardRecord` 先放在 `models/board/board.py`，后续 Item、File、Knowledge 按职责新增文件；替代方案是先用 `models/board.py`，但已知 Board 内包含多个子领域，后续必然再次迁移。
6. **【自主设计】Board API 建立 `board/api/` 子包。** 路由、DTO 与 Board 异常映射形成同一模块的接口层；应用级请求校验和兜底异常仍保留在公共 `api/errors.py`。未来其他业务模块可独立注册自己的路由与错误映射。
7. **【自主设计】仓库内部 import 一次性切换，不保留旧路径 shim。** 旧路径不是对外 API，兼容层会制造两套入口并违背“避免逻辑分散”；若发现仓库外消费者，实施立即停止并回到 Plan 补充兼容策略。
8. **【自主设计】测试按源码所有权重排并增加 AST 架构测试。** Board API、service、端口和 SQLite 实现测试归 `tests/board/` 的对应子目录，配置测试保留项目级；`tests/test_architecture.py` 自动阻止越界 import，不新增依赖。
9. **【自主设计】File、Knowledge 默认作为 Board 子模块。** 理由是当前 Board Spec 把文件、知识及其来源 Item 纳入 Board 边界；若未来 Spec 声明独立生命周期，可以通过移动模块和调整装配回退。
10. **【自主设计】跨模块只通过公开 service/facade、调用方 port 或稳定领域模型协作。** File 到 Knowledge 的具体调用暂用“出站 port 或 Board workflow”作为结构规则，方法签名留待 Knowledge Spec；替代方案是 service 直接依赖具体实现，但会形成循环和技术耦合。
11. **【自主设计】每份业务数据只有一个写入模块，复杂跨模块读取归 Query Service。** 理由是防止多个 Repository 共同修改同一表；后续模块 Plan 必须显式声明所有权，规则可随明确的新 Spec 调整。
12. **【自主设计】不建立全局 Unit of Work。** 模块内事务由模块 service 控制；跨数据库与对象存储使用幂等和补偿。替代方案是全局 UoW，但它无法提供真实跨存储原子性并会暴露所有 Repository。
13. **【自主设计】schema 演进采用触发式升级。** 当前纯移动不引入 migration；后续首次修改已有数据结构时，由所属模块引入版本化 migration。这样避免现在过度设计，同时不把 `CREATE TABLE IF NOT EXISTS` 当作长期方案。
14. **【自主设计】事件日志使用标准输出 JSON Lines。** 理由是结构化、可被部署环境采集且不需要新增配置或依赖；替代方案是本地日志文件，但需要轮转、磁盘故障和保留周期设计，后续可替换具体 EventLogger。
15. **【自主设计】trace 使用 UUID4 + ContextVar。** HTTP 入口生成、请求结束恢复，业务层只读取上下文；替代方案是显式把 trace ID 加到每个方法参数，但会污染所有业务接口。
16. **【自主设计】事件代码使用小写点分命名，步骤限定为层级边界。** 这既满足逐步追踪，又避免逐行日志造成噪声；事件代码表可随新模块在其 Plan 中扩展。
17. **【自主设计】结构化事件序列化失败时降级记录，业务流程 fail-open。** 理由是日志故障不应改变 Board 事务或 API 结果；通过标准错误兜底暴露日志问题，未来若审计要求 fail-closed 必须修改 Spec/Plan。

## 8. 分步骤实施与验证

### 步骤 1：编码前复核与行为快照

- 用 `verify_spec_baseline.py` 复核本 Plan 的 Spec 路径集合与摘要；不一致则停止编码并重新同步 Plan。
- 检查工作区，保护工程师已修改的 `specs/spec.md`、`src/underrevision/models/__init__.py` 和其他无关改动。
- 在移动前运行完整测试，记录当前通过数；若已有失败，先记录为基线，不能把失败误归因于重构。

验证：基线匹配；迁移前测试结果可复现；没有修改 Spec。

### 步骤 2：归位领域模型与 mock 身份

- 保留并完善现有 `underrevision.models` 包入口。
- 建立 `models/board/` 子包，将 `Board`、`Directory`、`BoardRecord` 移到 `models/board/board.py`；将 `UserIdentity` 移到 `models/auth.py`。
- 将固定用户实现移到 `auth/mock.py`，更新 Board service、API、Repository 和测试 import。
- 删除已经没有职责的 `board/models.py` 与顶层 `auth.py`，不保留重复定义。

验证：模型类只有一个定义位置；dataclass 字段、冻结与 slots 行为不变；固定用户值不变；相关单元测试通过。

### 步骤 3：建立 Board 端口并拆分 SQLite 具体实现

- 将 `BoardRepository`、`BoardUnitOfWork` 接口迁入 `board/ports/`；端口只依赖领域模型，不导入 FastAPI、SQLite、应用装配或具体实现。
- `persistence/db.py` 只保留 provider-neutral 的 `DBBase` 与最小连接/事务接口，不直接引用 `sqlite3.Connection`，也不负责 Board schema 初始化。
- 将 `SQLiteDB` 移到 `database/sqlite.py`；保持连接参数、PRAGMA 和路径行为不变。
- 将 `SQLiteBoardRepository`、`SQLiteUnitOfWork` 和 Board DDL 分别迁入 `board/persistence/sqlite/`；该子模块实现 Board 端口，并通过公共数据库契约管理连接和事务。
- 由应用装配显式调用 Board 的 SQLite schema 初始化，最终建表结果不变；`SQLiteDB` 不反向依赖 Board。
- 更新 app 装配和 service 的依赖，使 service 只依赖接口，具体实现仅由 `app.py` 创建并注入。

验证：`underrevision/persistence/` 内不存在 Board、SQLite 具体实现、SQL 或 schema；`board/ports/` 不含技术实现依赖；`SQLiteDB` 不依赖 Board；Repository 不含业务校验；事务回滚、唯一根目录、稳定排序、改名和删除测试全部保持通过。

### 步骤 4：收拢 Board HTTP 接口

- 将 Board 路由与 DTO 迁入 `board/api/`。
- 把 Board 领域异常映射迁入 `board/api/errors.py`；公共请求校验、未知异常记录和错误信封继续由顶层 API 公共代码负责。
- `app.py` 分别注册公共处理器和 Board 处理器，并包含 Board router。
- 删除不再承担职责的旧 `api/routes.py`、`api/schemas.py` 或其中的 Board 内容，避免双注册。

验证：OpenAPI 路径集合不变；CRUD 主流程及 404、409、422、500 响应正文不变；未知异常仍不泄漏内部文本。

### 步骤 5：实现 trace 上下文与结构化事件日志

- 建立 `EventLogger` 端口、ContextVar trace 上下文、领域模型 JSON 转换和标准输出 JSON Lines 实现。
- 在 HTTP 入口生成并清理 trace ID；在 Board API、service、SQLite adapter 和异常处理边界记录稳定事件。
- 由 `app.py` 创建具体 EventLogger 并注入业务组件；测试使用内存 fake 验证事件内容和顺序。
- 对成功、404、409、422、500、空列表、模型序列化失败及相邻请求 trace 隔离建立测试。

验证：第 5.4 节全部通过；日志失败不改变事务/API 行为；原有 API 响应断言保持不变。

### 步骤 6：重排测试、建立架构门禁并清理旧引用

- 将 Board 相关测试移到 `tests/board/`，按 API、service、ports、`persistence/sqlite` 职责组织；共享 fixture 保持在项目级 `tests/conftest.py`。
- 新增基于标准库 AST 的架构测试，验证第 6.4 节的禁止依赖；测试只分析源码 import，不扫描 `.venv`、生成物或测试自身。
- 更新全部源码和测试 import，删除只为旧目录存在的空文件。
- 使用文本搜索确认旧模型、旧 Board API、旧 SQLite/Repository 实现路径无残留引用。
- 检查新增与移动后的类、方法和重要事务分支仍有清晰中文注释；不借重构引入超长方法。

验证：原有行为测试数量与断言保持不变，另新增架构边界测试；不存在重复模型、重复路由、重复 Repository 实现或被禁止的 import。

### 步骤 7：最终验收

- 运行完整测试：`uv run pytest -q`。
- 做应用导入与装配 smoke test，确认默认配置下应用可创建且路由只注册一次。
- 对现有临时数据库完成创建、查询、改名、删除闭环，并验证重启后读取；不触碰仓库内 `.data/underrevision.db`。
- 捕获一条完整 CRUD 链路的 JSON 日志，验证 trace、用户、北京时间毫秒时间、事件代码、领域模型和错误码规则。
- 比较迁移前后依赖、配置、schema 和 API 合同，确认只有源码/测试路径与 import 发生变化。
- 再次复核 Spec 基线；若已变化，停止并返回 Plan 同步阶段。

## 9. Spec 追踪

| Spec 要求 | 结构策略 | 验收项 |
|---|---|---|
| 同一模块代码归同一目录 | Board API、service、错误和持久化实现归 `board/` | Board 逻辑不再散落到通用实现文件 |
| 大模块可按小模块分子目录 | Board 下分 `api/`、`ports/`、`persistence/sqlite/` | 业务端口与技术实现边界清晰 |
| 公共 persistence 只放接口 | 公共包只留 provider-neutral 的 DB/连接事务端口 | 公共包无 Board、SQLite、SQL、schema |
| 具体实现放对应模块 | SQLite DB 归数据库适配，Board SQLite 实现归 Board | app 只在装配点引用具体实现 |
| 领域模型放 `models` 并按职责拆分 | `models/auth.py`、`models/board/board.py`，后续按职责增文件 | 跨层类型只有一个定义来源 |
| Board 领域模型字段 | 移动但不改 `Board` 字段 | 模型和 API 测试保持原断言 |
| Repository 按聚合或模块拆分 | Board 端口和 SQLite 实现均归 Board | 其他模块不依赖 Board 接口或 SQL |
| Repository 不含业务逻辑 | 校验、删除保护、事务编排留 service | Repository 测试只验证数据交互 |
| 跨 Repository 流程由 service 控制事务 | BoardUnitOfWork 接口注入 service | 创建/删除整体提交或回滚 |
| DBBase 统一且支持多数据库扩展 | provider-neutral 接口与 SQLite 实现分离 | 公共接口无 SQLite/Board 依赖，app 可装配实现 |
| File 参数和返回尽量使用领域模型 | File 模型未来进入 `models/board/file.py` | 业务模块间不传散乱独立变量 |
| File 不渗透 Board 字段 | FileManageContext 保持独立；Board workflow 负责边界转换 | File service 不依赖完整 Board 对象 |
| Blob 不进入 DB | 公共 ObjectStorageBase + 独立 provider 模式 | DB 只保存 object_key 映射 |
| File 可调用 Knowledge | 通过出站 port 或 Board workflow，接口等待 Knowledge Spec | 不导入 Knowledge 具体 persistence |
| 每一步操作记录日志 | API、service、adapter 边界记录结构化事件 | CRUD 成功与失败链路均有连续事件 |
| traceID 在入口生成并传递 | HTTP middleware + ContextVar | 同请求一致、不同请求隔离 |
| 用户、北京时间、事件代码 | EventLogger 固定字段与 UTC+08:00 毫秒时间 | 每行 JSON 字段和格式校验通过 |
| 领域模型用 JSON 记录 | 集中 dataclass/Enum 序列化器 | Board、记录、列表和空结果为 JSON 值 |
| 异常记录错误码 | 领域/API 错误码映射 + INTERNAL_ERROR | 失败事件包含稳定 error_code |
| MVP 固定用户 | mock 实现归 auth，模型归 models | 用户名和 ID 不变 |
| 类、方法和重要分支需注释 | 移动时保留并补正模块/接口注释 | 代码审查无缺失或失真注释 |

## 10. 风险、破坏性变化与回退

- **import 破坏风险**：内部路径会改变。通过一次性更新仓库内全部引用和全文搜索控制；若发现仓库外依赖，停止实施并补充兼容方案。
- **路由重复风险**：新旧 router 同时注册会造成重复操作。迁移时先更新装配、验证路径集合，再删除旧模块，不保留双入口。
- **类型身份风险**：复制而非移动 dataclass 会导致相等性或类型判断异常。模型必须只有一个定义源，其他模块只 import。
- **事务退化风险**：拆分 Unit of Work 时可能改变提交/回滚时机。保持现有上下文协议与测试断言，禁止顺带重写事务语义。
- **schema 漂移风险**：移动 DDL 时可能产生无意差异。DDL 保持等价，并用现有 Repository/API 测试和 schema 检查确认；不对真实数据文件执行迁移。
- **循环依赖风险**：Board service、端口和具体实现容易反向引用。严格执行依赖方向：service 依赖 ports，SQLite 实现实现 ports，ports 不得依赖 service/API/具体实现。
- **共享 models 膨胀风险**：DTO、数据库行或临时对象进入 `models` 会形成公共垃圾场。通过领域模型准入规则和架构测试控制，模块内部临时类型保留在模块内。
- **边界测试僵化风险**：过度精确的路径断言会阻碍合理重构。测试只约束依赖方向和禁止层，不固定完整文件清单；结构变化时随已批准 Plan 同步更新。
- **未来数据所有权风险**：Item、File、Knowledge 的表尚未由 Spec 完整定义。本 Plan 不预分配写入权，要求各模块进入实现前单独审核，避免当前猜测变成事实。
- **日志量风险**：边界步骤日志会增加输出。禁止逐行、循环内和重复成功日志；需要采样或保留策略时另行设计，不能在业务代码中随意关闭必需事件。
- **敏感数据风险**：领域模型未来可能包含机密字段。集中序列化器必须支持显式脱敏，认证凭据、文件内容和 `extra_params` 中的敏感键不得原样记录。
- **trace 泄漏风险**：ContextVar 未恢复会造成请求串线。middleware 必须使用 token/finally 恢复，并通过相邻和并发请求测试验证。
- **日志故障风险**：fail-open 可能丢失审计事件。当前用标准错误兜底并测试；若日志成为合规事实源，需要新增可靠队列或持久化 Spec，而不是在本批次暗中改为 fail-closed。
- **工作区覆盖风险**：`models/__init__.py` 是工程师当前改动。实施时在其基础上完善，不删除或用旧版本覆盖；其他无关改动也不纳入任务。
- **回退方式**：按“模型/auth、持久化、API、测试”四个迁移批次反向恢复路径和 import；由于 schema、配置和数据不变，回退不需要数据恢复。若某批失败，只回退该批，不使用破坏性 Git 命令。

## 11. 待工程师审核的关键选择

1. BoardRepository 与 BoardUnitOfWork 归 `board/ports/`，不放入公共 `persistence`。
2. 公共 `persistence` 只保留 provider-neutral 的 DBBase 与最小连接/事务接口。
3. Board 的 SQLite Repository/UoW/DDL 归 `board/persistence/sqlite/`。
4. `SQLiteDB` 放入 `database/sqlite.py`，不继续与 `DBBase` 共处，也不负责 Board schema。
5. Board HTTP 层归 `board/api/`，顶层 `api` 只保留公共错误处理。
6. Board 领域模型采用 `models/board/board.py`，为已知 Item、File、Knowledge 模型保留按职责扩展空间。
7. 仓库内部旧 import 不保留兼容 shim；HTTP、配置、数据库与业务行为保持兼容。
8. 测试同步按模块重排，并用标准库 AST 增加依赖边界测试。
9. File、Knowledge 默认作为 Board 子模块；跨模块只走公开 service/facade、port 或领域模型。
10. 不建立全局 UoW；跨数据库和对象存储使用幂等、补偿与清理策略。
11. 未来模块必须声明数据所有权；首次非幂等 schema 演进时由所属模块引入版本化 migration。
12. 事件日志使用标准输出 JSON Lines；不新增日志文件、配置或第三方依赖。
13. trace ID 使用 UUID4 和 ContextVar，在 HTTP 入口生成并于请求结束清理。
14. 事件代码使用小写点分格式；“步骤”限定为 API、service、persistence 和错误边界。
15. 日志序列化/输出异常采用标准错误兜底且不改变业务结果；未来审计若要求 fail-closed 需重新修订 Spec/Plan。

## 12. 审核记录

- 2026-09-22：根据根 Spec 新增的模块化与领域模型约束重新同步 Plan；旧的 Board CRUD 实施 Plan 作废。
- 2026-09-22：根据工程师对模块所有权的复审，将 Board 端口收回 `board/ports/`，并将具体实现细分到 `board/persistence/sqlite/`；此前结构方案未获批准并被本版本取代。
- 2026-09-22：根据 File、Knowledge 扩展性复审，将 Board 模型改为子包，补充模块所有权、跨模块协作、事务/schema 演进和自动化依赖边界；同步加入 File 与 Object Storage 相关 Spec 基线。
- 2026-09-22：编码前基线复核发现根 Spec 新增事件记录要求，旧批准失效；同步结构化日志、trace 传播、字段格式与验证方案，未进入编码或创建新 Task。
- 当前审核状态：**待审核，未获得编码批准**。
