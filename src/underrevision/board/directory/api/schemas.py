"""Directory HTTP 请求与响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from underrevision.models.board.directory import DirectoryTreeNode, DirectoryView


class DirectoryCreateRequest(BaseModel):
    """创建目录请求；空父目录表示创建在 Board 顶层。"""

    model_config = ConfigDict(extra="forbid")

    dir_name: str
    parent_id: str | None = None


class DirectoryUpdateRequest(BaseModel):
    """目录改名或移动请求；显式空父目录表示移动到顶层。"""

    model_config = ConfigDict(extra="forbid")

    dir_name: str | None = None
    parent_id: str | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> DirectoryUpdateRequest:
        """拒绝把目录名称显式设置为空值。"""

        if "dir_name" in self.model_fields_set and self.dir_name is None:
            raise ValueError("目录名称不能为 null")
        return self


class DirectoryResponse(BaseModel):
    """不暴露内部根目录 ID 的目录响应。"""

    dir_id: str
    dir_name: str
    parent_id: str | None
    board_id: str
    creator_id: str

    @classmethod
    def from_view(cls, directory: DirectoryView) -> DirectoryResponse:
        """将目录查询模型映射为 API 响应。"""

        return cls(
            dir_id=directory.dir_id,
            dir_name=directory.dir_name,
            parent_id=directory.parent_id,
            board_id=directory.board_id,
            creator_id=directory.creator_id,
        )


class DirectoryTreeNodeResponse(DirectoryResponse):
    """包含子目录的递归目录树节点。"""

    children: list[DirectoryTreeNodeResponse]

    @classmethod
    def from_node(cls, node: DirectoryTreeNode) -> DirectoryTreeNodeResponse:
        """递归映射领域目录树。"""

        return cls(
            dir_id=node.dir_id,
            dir_name=node.dir_name,
            parent_id=node.parent_id,
            board_id=node.board_id,
            creator_id=node.creator_id,
            children=[cls.from_node(child) for child in node.children],
        )


class DirectoryTreeResponse(BaseModel):
    """目录树列表信封。"""

    directories: list[DirectoryTreeNodeResponse]
