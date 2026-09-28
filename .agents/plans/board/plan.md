<!-- SPEC_BASELINE_START -->
# Spec 基线

- 同步时间：2026-09-26T19:47:57+08:00
- 状态：已完成

| Spec 路径 | SHA-256 |
|---|---|
| `specs/spec.md` | `d06db085f1604c65f49d8278a745b824e148cb558b4809b0adf1b31374596b1a` |
| `specs/board/spec.md` | `c0fd3f4fa13873ca25bd5e79a22522c01b981fc1da7ca6063489ff1dd4d1a7ba` |
| `specs/board/spec.models.md` | `cc15d299fac59e33da92271050cc530c1a26b06727e6cfb9dfcb9ad72569b541` |
| `specs/board/file/spec.md` | `9ee2d92829cc59559333e0ab7767daf4088ec1fb6217d25b06cf3c2f363f630a` |
| `specs/board/file/spec.models.md` | `19d9cb6d7dd5e36ab1724abedff23f53871d761ea086b887770f56c1f3d0f226` |
| `specs/board/item/spec.item.md` | `fedbeb5bd0b3a335c103fbef6b3ca5fb927f31262b9ff9fd2df97e1fadcb4d48` |
| `specs/board/item/spec.item.snip.md` | `e9720200b8c93717fcf5b93a727bff2e1dfbaa6b79fcd23c194e097497f4393a` |
| `specs/persistence/object-storage/spec.md` | `99110f6cf24a9c98279cec7400ccf548fe94435db1bd5605cc369061cd858b0d` |
| `specs/persistence/repository/spec.md` | `b3e565e32683032927f14618b8853fbfcf236c84602affd75b1f718da6ebfe84` |
<!-- SPEC_BASELINE_END -->

# PDF、Word 与文本文件上传 Plan

## 1. 范围与状态

- 本 Plan 只属于后端项目 `UnderRevision`，负责扩展现有本地文件 Item，使其在保留 UTF-8 文本的同时支持 PDF、旧版 Word DOC 和 Word DOCX。
- 继续使用 `POST /api/v1/boards/{board_id}/items/files` 一次完成对象上传与 Item 创建；查询、下载、修改、删除及内部 Snip 生命周期接口均不改路径。
- 只做确定性的原始文件上传、完整性校验、对象存储和原样下载；不做正文提取、OCR、预览、格式转换、病毒扫描、知识治理或内容索引。
- 保留现有 20 MiB 大小上限、SHA-256、对象原子首胜、Snip 复用/恢复、孤儿扫描和最终事务，不增加数据库字段或迁移。
- 相邻前端项目是独立项目，不属于本 Plan；其文件选择器、文案和前端验收必须另行同步自己的 Spec/Plan。
- 本次为实质性 Plan 同步，旧 Plan 的 UTF-8-only 自主设计及其历史批准不再适用；当前状态为待工程师审核。

## 2. 实际读取的 Spec 与关系

| Spec | 与本次修改的关系 |
|---|---|
| `specs/spec.md` | 模块内聚、领域模型、日志、注释和单方法长度约束 |
| `specs/board/spec.md` | Board 是文档 Item 的可见资源边界 |
| `specs/board/spec.models.md` | Item 继续通过 `SNIP` 关联文件来源，不扩展 Item schema |
| `specs/board/file/spec.md` | 文件上传、下载、对象优先提交、复用/恢复和孤儿收敛主流程 |
| `specs/board/file/spec.models.md` | 文件操作继续通过 `FileManageContext` 封装，不渗入 Board 字段 |
| `specs/board/item/spec.item.md` | 当前处理“文档”，本地文件是当前唯一 Item 导入来源 |
| `specs/board/item/spec.item.snip.md` | Snip 保存名称、大小、指纹、object key 和状态；本次不增加格式字段 |
| `specs/persistence/object-storage/spec.md` | 任意文档 Blob 存对象存储，数据库只保留映射 |
| `specs/persistence/repository/spec.md` | 文件类型判断属于 File Service，不进入 Repository |

已枚举但未读取 `specs/auth/spec.md`、`specs/board/directory/spec.directory.md`、`specs/persistence/db/spec.md`：本次不改变身份、目录行为、数据库 provider 或 schema。未读取相邻前端项目规范，因为它不属于本 Plan 的项目边界。

## 3. 冲突与缺口检查

### 3.1 无阻塞冲突

1. 后端 Spec 使用“文件”“文档”和 Blob，不要求内容必须是 UTF-8；`specs/board/item/spec.item.md` 当前明确为“目前只处理文档”。
2. PDF、DOC、DOCX 都是文档文件，原始字节进入对象存储并由 Snip/Item 建立映射，能够同时满足 File、Item、Snip 和 ObjectStorage Spec。
3. File Spec 把内容解析交给知识治理链路，并未要求上传时解析；本 Plan 明确不调用尚未实现的知识治理或内容解析模块。
4. 当前 UTF-8 强制校验来自旧 Plan 和实现，不是 Spec 约束，可以由本 Plan 的新自主设计替换。

### 3.2 Spec 未约束事项

Spec 未规定支持格式清单、文件格式识别算法、HTTP MIME、大小上限配置名和错误映射。本 Plan 在第 4、5、8 节作最小、可逆的自主设计，不要求修改 Spec。

## 4. 对外合同

### 4.1 上传接口保持不变

```http
POST /api/v1/boards/{board_id}/items/files
Content-Type: multipart/form-data
```

请求字段继续为 `file`、`item_name`、`finger_print`、`size`，以及可选 `directory_id`、重复 `categories`。成功仍返回 `201 ItemResponse` 和强 `ETag`；失败继续使用现有统一错误信封。

### 4.2 支持的文件

| 类别 | 文件名规则 | 后端实际内容校验 | 下载 Content-Type |
|---|---|---|---|
| UTF-8 文本 | 保持现状，不新增扩展名白名单 | 全流严格 UTF-8，允许 UTF-8 BOM 和空文件 | `text/plain; charset=utf-8` |
| PDF | 扩展名 `.pdf`，大小写不敏感 | 首部必须为 `%PDF-` | `application/pdf` |
| Word DOC | 扩展名 `.doc`，大小写不敏感 | 首部必须为 OLE Compound File 签名 `D0 CF 11 E0 A1 B1 1A E1` | `application/msword` |
| Word DOCX | 扩展名 `.docx`，大小写不敏感 | 首部必须为 ZIP local-file 签名 `PK\x03\x04` | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` |

**【自主设计】** `.pdf`、`.doc`、`.docx` 是保留扩展名：扩展名与对应签名不一致时返回 `422 INVALID_ITEM_FILE_REQUEST`，不得退化成文本接受。其他扩展名继续按 UTF-8 文本校验，从而保留当前对 `.txt`、`.md`、`.csv`、`.json`、`.yaml`、源代码等内容的兼容性。

**【自主设计】** multipart 自报 MIME 仅作传输元数据，不参与信任判断。`.docm`、`.odt`、图片、音视频、普通 ZIP 和其他任意二进制文件不在本次支持范围。

### 4.3 下载行为

- 下载路径与 `Content-Disposition` 文件名不变，按 Snip 原始名称返回附件。
- **【自主设计】** 响应 Content-Type 由已经受约束的保留扩展名映射；其他文件仍返回 UTF-8 文本类型。不向 Item/Snip API 响应增加 MIME 字段，也不为此修改数据库。
- 返回内容必须与对象存储中的原始字节完全一致；不得转码、解压或修改 PDF/Word 内容。

### 4.4 错误语义

- 文件名、扩展名/签名不匹配、非支持二进制内容：`422 INVALID_ITEM_FILE_REQUEST`。
- 声明大小或 SHA-256 与实际字节不一致：`422 FILE_INTEGRITY_MISMATCH`。
- 声明或实际内容超过大小上限：沿用现有稳定 422 合同。
- 已存在对象缺失、损坏或身份冲突：保持现有 `409 FILE_OBJECT_UNAVAILABLE`。

## 5. 模块与数据设计

### 5.1 File 领域内聚

1. 在 `board/file` 内增加小型文件格式分类/流式校验能力，根据规范化文件名选择 `TEXT`、`PDF`、`DOC` 或 `DOCX`。
2. **【自主设计】** 校验器包装上传异步分块：缓存至多 8 个首部字节进行二进制签名判断；文本使用增量 UTF-8 解码器；所有分块仍立即向对象存储传递，不把完整文件载入内存。
3. 校验器在流结束时完成空文件、截断签名和 UTF-8 尾部检查；失败由对象存储现有临时文件清理路径回收 `.part`。
4. 格式判断属于 File 领域，不放进 API route、ItemService、Repository 或通用 ObjectStorage 端口。

### 5.2 ObjectStorage 恢复为通用 Blob 端口

1. LocalObjectStorage 继续负责安全 key、临时文件、大小/SHA-256、fsync 和原子不覆盖安装。
2. 移除对象存储端口中“必须是 UTF-8 文本”的特化错误/注释；格式校验由传入的已包装流完成，异常原样传播并触发临时文件清理。
3. 对象身份、object key、并发首胜、stat/read/list/delete 语义均不改变，PDF/Word 与文本共享现有 Snip 复用和维护流程。

### 5.3 模型、数据库与配置

- Snip 已有 `name`、`size`、`finger_print` 和 `object_key` 足以支持本次能力；不增加 MIME/格式列，不修改 Repository 或 SQLite schema。
- `FileManageContext` 保持 Spec 定义字段；格式分类是本次请求内的值对象/枚举，不扩大跨模块模型。
- **【自主设计】** 保留现有 `file_config.max_text_size_bytes` 配置键及 20 MiB 默认值，避免为了命名准确性引入无关配置迁移；代码注释要说明它在兼容期内实际约束所有上传文件。
- 不新增第三方文件识别库；格式签名使用标准库和常量实现，避免把内容解析依赖带入确定性文件模块。

### 5.4 既有生命周期保持

- 上传仍先校验 Board/目录与请求元数据，再准备对象，最后在一个 IMMEDIATE 事务中收敛 Snip 并创建 Item。
- ACTIVE/REVOKE 对象复用、损坏重建、对象成功但 DB 失败后的孤儿扫描、最后引用删除后的宽限期清理均不得因文件格式变化而分叉。
- 新对象通过上传流完成格式校验；复用既有对象时改为读取并校验对象存储中的内容，不读取或信任本次重复请求体。这样历史上扩展名与内容不一致的对象不能继续创建新 Item，同时不改变其已有 Item 的下载和清理能力。

## 6. 实施步骤与验证

### 步骤 1：建立格式分类与流式校验

- 定义受支持格式及 Content-Type 映射，集中处理扩展名大小写、保留扩展名和签名常量。
- 实现包装异步分块的格式校验器，保留 UTF-8 增量校验并增加 PDF/DOC/DOCX 首部校验。
- 使用类注释、方法注释和关键分支注释说明“格式校验而非内容解析”、保留扩展名优先级和流结束检查。

验证：分块边界落在签名内部仍可识别；大小写扩展名可用；截断、伪装格式、任意二进制和非 UTF-8 文本被拒绝；失败不留下正式对象或 `.part`。

### 步骤 2：让对象存储只处理 Blob 完整性

- 从 LocalObjectStorage 移除 UTF-8 decoder 和 `ObjectContentTypeError`，保留大小、SHA-256、原子安装及清理。
- FileService 在调用 `put_if_absent` 前用格式校验流包装原始 chunks，并把格式错误稳定转换为 `InvalidItemFileRequestError`。

验证：对象存储单测可写入任意二进制 Blob，但 FileService 仍只允许计划支持的文档；size/hash 错误与格式错误保持不同稳定错误码。

### 步骤 3：下载 Content-Type 与 API 回归

- 由 File 领域提供基于规范化文件名的下载 Content-Type，Item route 不复制扩展名判断。
- 保持原文件名编码、Content-Length、Board/ACTIVE Item/Snip 校验和惰性读取。

验证：文本、PDF、DOC、DOCX 下载的 Content-Type、Content-Disposition、Content-Length 和字节内容正确；不存在或损坏对象的错误合同不回退。

### 步骤 4：端到端和生命周期回归

- API 测试分别上传/下载 UTF-8、PDF、DOC、DOCX，并覆盖客户端伪造 MIME、扩展名/签名不匹配、任意二进制、超限和 hash/size 不符。
- 回归既有对象复用：合法对象不读取重复请求体；历史上扩展名与内容不一致的对象不得创建新的 Item。
- 回归重复上传复用同一 Snip、跨 Board 共享、REVOKE 恢复、损坏对象重建、并发首胜、孤儿扫描和删除清理。
- 运行受影响单测、API/OpenAPI/架构测试、完整测试、Spec 基线复核及 `git diff --check`。

## 7. 风险与回退

- **格式校验强度：** 本次只检查文件容器/首部签名，不验证 PDF 语法、DOC 内部流或 DOCX 包结构；它能阻止明显误传，但不是安全扫描或完整格式认证。后续若引入解析模块，应在独立 Plan 中加强验证。
- **历史文件：** 旧实现可能已接受“使用 `.pdf/.doc/.docx` 文件名但内容其实是 UTF-8 文本”的对象。新上传会拒绝这种组合；历史对象不迁移，仍可按现有 Snip 下载和清理。
- **资源使用：** 仍采用分块上传和框架临时文件，最大 20 MiB；校验器仅缓存固定长度首部，不新增整文件内存占用。
- **回退：** 本次无 schema、object key 或数据迁移。回退代码即可恢复 UTF-8-only 新上传；已经存储的 PDF/Word 仍是可枚举、可下载和可清理的普通 Blob，不会破坏 Snip 生命周期。

## 8. 自主设计项汇总

1. **支持集合：** 保留所有 UTF-8 文本，并新增 `.pdf`、`.doc`、`.docx`；不顺带开放所有二进制或 `.docm`。
2. **识别规则：** 保留扩展名选择二进制格式，服务端校验固定首部签名，不信任 multipart MIME；替代方案是仅看扩展名或引入完整解析库，前者过弱、后者超出范围。
3. **模块归属：** 格式校验放在 File 领域的流包装器，对象存储恢复为通用 Blob 完整性端口；替代方案是在 LocalObjectStorage 写死格式，会污染 provider 抽象。
4. **下载 MIME：** 根据受约束扩展名映射标准 Content-Type，不持久化 MIME，不改 Snip/数据库；未来若需要展示或外部导入的无扩展名文件，再单独扩展模型。
5. **大小配置：** 保持 20 MiB 和旧配置键，不在本次做配置重命名或兼容迁移。
6. **依赖边界：** 不增加第三方识别/解析依赖，不解析正文、宏、PDF 对象或 OOXML XML。

## 9. 审核状态

- 没有待工程师回答的阻塞问题。
- 请重点审核：支持格式集合、仅做首部签名校验、保留 20 MiB/旧配置键、下载 MIME 不入库，以及知识治理/内容解析明确不在范围内。
- 审核记录：2026-09-26 工程师确认后端 Spec 不限制 UTF-8，要求无冲突时自主制定 Plan；本版已完成同步，尚未批准编码。
