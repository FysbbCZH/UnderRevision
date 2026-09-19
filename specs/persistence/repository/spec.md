# 业务记录持久化

## 目标

- 业务记录的持久化，只负责数据交互和封装。访问数据库时，不注重具体的数据库类型，而是调用 `DBBase` 、`ObjectStorageBase`
  提供的方法。
- 按聚合、业务实体或模块拆分 Repository

## 约束

AI必须严格按照以下约束进行设计和开发

### 职责边界

- 不要将具体的业务逻辑塞进 repository 中
- 如果需跨多个 repository 的流程，应当有业务 service 编排，并由 service 控制事务。
- 太复杂的查询需单独用 Query service 管理，不塞进一个 repository 中，尽量避免持久化类污染和耦合。