from enum import uniquefrom enum import Enum

# 文件管理的领域模型

## 目标

- 这里定义了文件管理所需的领域模型
- 方法间参数传递，和返回结果时，尽量使用领域模型封装，不要让独立变量乱飞

## 详细设计

### 文件管理上下文 `FileManageContext`

封装管理一个文件所需要的全部数据

```python
class FileManageContext:
    file_name: str  # 文件的名称
    file_key: str  # 文件在对象存储的标记
    file_hash: str | None  # 【可选】记录文件整体hash值
    board_id: str  # 文件所属的board
    item_id: str  # 文件的item编号
    item_type: str  # 文件在board的所属板块类型
    user_id: str  # 触发本次文件管理操作的用户ID
    operation: Operation  # 文件操作，必须是枚举中的一个值
    version: str
```

#### 文件操作枚举 `Operation`

规定了允许的文件操作

```python
@unique
class Operation(Enum):
    upload = 1
    download = 2
    delete = 3
    revoke = 4  # 使一个文件失效，之后的知识治理不会使用实效的文件
    recover = 5  # 将实效的文件恢复到可使用状态
```

## 约束

AI必须严格按照以下约束进行设计和开发

