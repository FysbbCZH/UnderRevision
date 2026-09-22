"""Directory 领域异常。"""


class DirectoryError(Exception):
    """所有可预期 Directory 业务异常的基类。"""

    error_code = "DIRECTORY_ERROR"


class DirectoryNotFoundError(DirectoryError):
    """表示目录不存在、不可见或是不可操作的根目录。"""

    error_code = "DIRECTORY_NOT_FOUND"


class InvalidDirectoryRequestError(DirectoryError):
    """表示目录名称或修改请求不符合领域约束。"""

    error_code = "INVALID_DIRECTORY_REQUEST"


class DirectoryNameConflictError(DirectoryError):
    """表示同一父目录下已经存在同名目录。"""

    error_code = "DIRECTORY_NAME_CONFLICT"


class DirectoryCycleError(DirectoryError):
    """表示移动目录会形成自身引用或祖先环。"""

    error_code = "DIRECTORY_CYCLE"


class DirectoryDepthExceededError(DirectoryError):
    """表示创建或移动后的目录树会超过配置深度。"""

    error_code = "DIRECTORY_DEPTH_EXCEEDED"
