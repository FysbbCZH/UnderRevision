"""Board 业务异常。"""


class BoardError(Exception):
    """所有可预期 Board 业务异常的基类。"""

    error_code = "BOARD_ERROR"


class BoardNotFoundError(BoardError):
    """表示当前用户无法找到指定 Board。"""

    error_code = "BOARD_NOT_FOUND"


class BoardNotEmptyError(BoardError):
    """表示 Board 含有根目录之外的内容，不能删除。"""

    error_code = "BOARD_NOT_EMPTY"


class InvalidBoardNameError(BoardError):
    """表示 Board 名称不符合领域约束。"""

    error_code = "INVALID_BOARD_NAME"
