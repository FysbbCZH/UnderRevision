"""Item 创建用例依赖的内部文件能力端口。"""

from __future__ import annotations

from collections.abc import AsyncIterable
from typing import Protocol

from underrevision.board.file.models import PreparedFile
from underrevision.board.file.ports.unit_of_work import FileUnitOfWork
from underrevision.models.board.snip import Snip


class ItemFileManager(Protocol):
    """隔离 Item 应用层与具体对象存储及 FileService 实现。"""

    async def prepare_file(
        self,
        file_name: str,
        finger_print: str,
        size: int,
        chunks: AsyncIterable[bytes],
    ) -> PreparedFile:
        """使文件对象完整就绪，但不提交最终 Snip。"""

    def converge_snip(
        self,
        unit_of_work: FileUnitOfWork,
        prepared: PreparedFile,
    ) -> Snip:
        """在调用方事务内创建或激活 Snip。"""
