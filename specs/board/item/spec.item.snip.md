# snip 文件对象记录

## 目标

- snip是文件实体的记录，是item最典型的一种来源
- 一个snip记录文件的基本元数据，也记录了文件在对象存储中的 object_key

## 配置项

### 配置文件

```yaml
object_config:
  grace_period: # 记录的宽限期，单位秒
    snip: # 默认30秒
```

## 详细设计

### 领域模型

```python
class Snip:
    snip_id: str  # 逻辑ID
    type: SnipType  # 类型
    source: SnipSource  # 来源
    finger_print: str  # 实体对象的指纹，用于判断对象存储里的数据是否已经全量就绪
    name: str  # 名称，默认为对象的文件名
    size: int  # 占用空间，单位字节
    object_key: str  # 对象存储key
    status: SnipStatus  # 记录的状态
    update_at: datetime  # 最新一次的更新时间


@unique
class SnipType(Enum):
    FILE  # 文件对象


@unique
class SnipSource(Enum):
    LOCAL  # 本地上传


class SnipStatus(Enum):
    PENDING  # 准备中，对应的文件实体还未准备完成
    ACTIVE  # 活动状态，标识文件实体可用
    REVOKE  # 失效，对应的实体已经失效，如果想重新使用，需要重新准备
    DELETE  # 已删除，对应的实体已经从对象存储完全删除
```


