"""MVP 阶段的固定用户身份。"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class UserIdentity:
    """表示一次业务操作使用的用户身份。"""

    user_name: str
    user_id: str


DEV_USER = UserIdentity(user_name="dev_user", user_id="dev123456")

