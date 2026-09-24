# Board 领域模型

## 目标

- 这里定义了Board相关的领域模型

## 详细设计

### board

```python
class Board:
    board_id: str  # 唯一编号
    board_name: str  # 名称
    creator_id: str  # 创建人ID
```

### item

```python
class Item:
    item_id: str  # 唯一编号
    item_name: str  # 名称，可重复
    item_source_type: ItemSourceType  # item来源类型
    item_source_id: str  # 对应来源的id，需要结合来源类型确定
    item_category: list[BoardCategory]  # 所属类别列表
    directory_id: str  # 所属目录ID
    board_id: str  # 所属Board编号
    creator_id: str  # 创建人ID
    status: ItemStatus  # item的状态
    revision: str  # 用于乐观锁
    extra_params: dict | None  # 其他参数信息，放在一个字典里存储，方便扩展


@unique
class ItemSourceType(Enum):
    SNIP  # 文件对象记录


@unique
class BoardCategory(Enum):
    ALL  # 特殊标识，表示所有类别都可以使用该item
    REFERENCE  # 参考文献
    TEMPLATE  # 产物模板
    DATA  # 数据来源
    SOURCE  # 可用资源
    PRODUCT  # 产物


@unique
class ItemStatus(Enum):
    PENDING  # 正在准备
    ACTIVE  # 可用
    REVOKE  # 失效，但可以恢复
    DELETE  # 永久删除，不可恢复
```

### Directory

```python
class Directory:
    dir_id: str  # 逻辑ID
    dir_name: str  # 目录名称，同级目录名称不可重复，board根目录名称为 '~/'
    parent_id: str | None  # 上级目录ID，board根目录为None
    board_id: str  # 目录所属board的ID
    creator_id: str  # 创建人ID
```

### knowledge 【未实现】

### prod 【未实现】

## 约束

AI必须严格按照以下约束进行设计和开发

