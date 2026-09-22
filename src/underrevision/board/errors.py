"""Board 业务异常。"""


class BoardError(Exception):
    """所有可预期 Board 业务异常的基类。"""


class BoardNotFoundError(BoardError):
    """表示当前用户无法找到指定 Board。"""


class BoardNotEmptyError(BoardError):
    """表示 Board 含有根目录之外的内容，不能删除。"""


class InvalidBoardNameError(BoardError):
    """表示 Board 名称不符合领域约束。"""

