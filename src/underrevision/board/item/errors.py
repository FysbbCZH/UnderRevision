"""Item 领域稳定错误。"""


class ItemError(Exception):
    """所有可映射为稳定 API 合同的 Item 错误。"""

    error_code = "ITEM_ERROR"


class ItemNotFoundError(ItemError):
    """Item 不存在、已删除或不可见。"""

    error_code = "ITEM_NOT_FOUND"


class ItemRevisionConflictError(ItemError):
    """客户端提交的 revision 已经过期。"""

    error_code = "ITEM_REVISION_CONFLICT"


class InvalidItemRequestError(ItemError):
    """Item 名称、分类或修改字段非法。"""

    error_code = "INVALID_ITEM_FILE_REQUEST"
