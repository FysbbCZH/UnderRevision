"""文件与 Snip 领域错误。"""


class FileError(Exception):
    """所有可映射为稳定 API 合同的文件错误。"""

    error_code = "FILE_ERROR"


class SnipNotFoundError(FileError):
    """Snip 不存在、已删除或不可见。"""

    error_code = "SNIP_NOT_FOUND"


class SnipNotActiveError(FileError):
    """Snip 尚未准备完成。"""

    error_code = "SNIP_NOT_ACTIVE"


class FileIntegrityMismatchError(FileError):
    """上传内容与声明元数据不一致。"""

    error_code = "FILE_INTEGRITY_MISMATCH"


class InvalidItemFileRequestError(FileError):
    """文件名、指纹、大小或内容类型非法。"""

    error_code = "INVALID_ITEM_FILE_REQUEST"


class FileObjectUnavailableError(FileError):
    """数据库记录对应的物理对象不可用。"""

    error_code = "FILE_OBJECT_UNAVAILABLE"
