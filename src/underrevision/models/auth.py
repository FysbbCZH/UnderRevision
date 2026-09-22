"""认证边界使用的领域身份模型。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class UserIdentity:
    """表示一次业务操作使用的用户身份。"""

    user_name: str
    user_id: str
