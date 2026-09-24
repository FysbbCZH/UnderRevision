"""Item HTTP 请求与响应模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from underrevision.models.board.item import (
    BoardCategory,
    ItemDirectoryTree,
    ItemDirectoryTreeNode,
    ItemView,
)


class ItemUpdateRequest(BaseModel):
    """Item 可修改字段；字段是否出现由路由传给领域服务。"""

    model_config = ConfigDict(extra="forbid")

    item_name: str | None = None
    directory_id: str | None = None
    categories: list[str] | None = None

    @model_validator(mode="after")
    def reject_explicit_nulls(self) -> ItemUpdateRequest:
        """名称和分类不能显式清空，目录 null 则表示移动到根目录。"""

        if "item_name" in self.model_fields_set and self.item_name is None:
            raise ValueError("Item 名称不能为 null")
        if "categories" in self.model_fields_set and self.categories is None:
            raise ValueError("Item 分类不能为 null")
        return self


class ItemResponse(BaseModel):
    """Item 资源响应；根级 Item 的 directory_id 为 null。"""

    item_id: str
    item_name: str
    item_source_type: str
    item_source_id: str
    item_category: list[BoardCategory]
    directory_id: str | None
    board_id: str
    creator_id: str
    status: str
    revision: str
    extra_params: dict[str, object] | None

    @classmethod
    def from_view(cls, item: ItemView) -> ItemResponse:
        """映射 Item 查询视图。"""

        return cls(
            item_id=item.item_id,
            item_name=item.item_name,
            item_source_type=item.item_source_type.value,
            item_source_id=item.item_source_id,
            item_category=list(item.item_category),
            directory_id=item.directory_id,
            board_id=item.board_id,
            creator_id=item.creator_id,
            status=item.status.value,
            revision=item.revision,
            extra_params=item.extra_params,
        )


class ItemDirectoryTreeNodeResponse(BaseModel):
    """含直属 Item 与递归子目录的目录节点。"""

    dir_id: str
    dir_name: str
    parent_id: str | None
    board_id: str
    creator_id: str
    items: list[ItemResponse]
    children: list[ItemDirectoryTreeNodeResponse]

    @classmethod
    def from_node(
        cls,
        node: ItemDirectoryTreeNode,
    ) -> ItemDirectoryTreeNodeResponse:
        """递归映射组合查询节点。"""

        return cls(
            dir_id=node.dir_id,
            dir_name=node.dir_name,
            parent_id=node.parent_id,
            board_id=node.board_id,
            creator_id=node.creator_id,
            items=[ItemResponse.from_view(item) for item in node.items],
            children=[cls.from_node(child) for child in node.children],
        )


class ItemDirectoryTreeResponse(BaseModel):
    """Board 根级 Item 与可见目录树信封。"""

    root_items: list[ItemResponse]
    directories: list[ItemDirectoryTreeNodeResponse]

    @classmethod
    def from_tree(cls, tree: ItemDirectoryTree) -> ItemDirectoryTreeResponse:
        """映射组合树查询结果。"""

        return cls(
            root_items=[ItemResponse.from_view(item) for item in tree.root_items],
            directories=[
                ItemDirectoryTreeNodeResponse.from_node(node)
                for node in tree.directories
            ],
        )
