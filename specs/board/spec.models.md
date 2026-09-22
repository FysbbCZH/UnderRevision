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
    item_type: str  # item的类型，如pdf、jpg等，不填默认default，视为文档处理
    item_source_type: ItemSourceType  # item来源类型
    item_category: list[BoardCategory]  # 所属类别列表
    directory_id: str  # 所属目录ID
    board_id: str  # 所属Board编号
    creator_id: str  # 创建人ID
    object_key: str | None  # 对应的文件对象存储key，用来反查原数据
    extra_params: dict | None  # 其他参数信息，放在一个字典里存储，方便扩展
```

### ItemSourceType

item的来源，目前仅支持本地上传，外部引入未来再扩展

```python
@unique
class ItemSourceType(Enum):
    LOCAL  # 从本地上传的文件
```

### category

```python
@unique
class BoardCategory(Enum):
    ALL  # 特殊标识，表示所有类别都可以使用该item
    REFERENCE  # 参考文献
    TEMPLATE  # 产物模板
    DATA  # 数据来源
    SOURCE  # 可用资源
    PRODUCT  # 产物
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

