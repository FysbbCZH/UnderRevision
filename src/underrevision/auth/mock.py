"""本地 MVP 使用的固定身份适配器。"""

from underrevision.models.auth import UserIdentity


DEV_USER = UserIdentity(user_name="dev_user", user_id="dev123456")
