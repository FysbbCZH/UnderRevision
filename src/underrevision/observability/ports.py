"""结构化事件记录的公共端口。"""

from __future__ import annotations

import sys
from typing import Protocol


class EventLogger(Protocol):
    """记录一个带当前 trace 上下文的业务事件。"""

    def record(
        self,
        event_code: str,
        user_id: str,
        domain_model: object,
        error_code: str | None = None,
    ) -> None:
        """记录结构化事件，异常事件额外携带稳定错误码。"""


def safe_record_event(
    event_logger: EventLogger | None,
    event_code: str,
    user_id: str,
    domain_model: object,
    error_code: str | None = None,
) -> None:
    """隔离日志端口故障，确保可观测性不会改变业务结果。"""

    if event_logger is None:
        return
    try:
        event_logger.record(event_code, user_id, domain_model, error_code)
    except Exception:
        # 连具体 logger 都未能守住边界时，只输出固定文本，避免二次序列化失败。
        try:
            sys.stderr.write('{"event_code":"event.logging.failed"}\n')
        except Exception:
            pass
