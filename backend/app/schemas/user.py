"""用户注册、登录与公开信息结构。"""

"""
本文件定义了用户注册、登录、公开信息三组 Pydantic Schema，用Annotated 把校验规则抽成可复用的类型别名
让字段更干净、规则集中管理

datetime: 用于 created_at字段
Annotated: 核心工具，把“类型 + 附加约束”打包称一个可复用的别名
ConfigDict / Field / StringConstraints: Pydantic v2 的配置、字段约束、字符串约束工具
"""

from datetime import datetime
from typing import Annotated

from pydantic import ConfigDict, Field, StringConstraints, model_validator

from app.schemas.base import ApiSchema

# 把校验规则定义一次，到处引用（值得学习的设计）
Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,  # 校验前先 strip()
        pattern=r"^[A-Za-z0-9_]{3,50}$",  # 正则约束，只允许 A-Za-z0-9_,长度3-50
    ),
]

# 注册密码
# repr = False 打印/日志/异常信息里不显示密码明文。
RegisterPassword = Annotated[str, Field(min_length=8, max_length=128, repr=False)]

# 登录密码
LoginPassword = Annotated[str, Field(min_length=1, max_length=128, repr=False)]

# 昵称
Nickname = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]


class UserRegister(ApiSchema):
    """注册请求，不允许客户端指定用户权限或密码哈希"""

    model_config = ConfigDict(
        extra="forbid"
    )  # extra = "forbid" 关键安全配置，对多余字段直接报错

    username: Username
    password: RegisterPassword
    nickname: Nickname | None = None


class UserLogin(ApiSchema):
    """登录请求"""

    model_config = ConfigDict(extra="forbid")

    username: Username
    password: LoginPassword


# 出参（响应）模型
class UserPublic(ApiSchema):
    """可返回客户端的用户公开信息"""

    id: int
    username: str
    nickname: str
    avatar: str | None = None
    bio: str | None = None
    created_at: datetime


class UserAuthData(ApiSchema):
    """注册或登录成功后的数据"""

    token: str = Field(repr=False)
    user_info: UserPublic


class UserProfileUpdate(ApiSchema):
    """只允许修改当前用户的昵称和简介"""

    model_config = ConfigDict(extra="forbid")

    nickname: Nickname | None = None
    bio: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_update(self) -> "UserProfileUpdate":
        """
        拒绝空更新和显式清空昵称

        Returns:
            通过更新规则校验的请求。

        Raises:
            ValueError: 没有更新字段，或将昵称显式设为空。
        """
        if not self.model_fields_set:
            raise ValueError("至少提供一个更新字段")
        if "nickname" in self.model_fields_set and self.nickname is None:
            raise ValueError("昵称不能为 null")
        return self


class UserPasswordChange(ApiSchema):
    """修改当前用户密码、不接受用户 ID或版本号"""

    model_config = ConfigDict(extra="forbid")

    old_password: LoginPassword
    new_password: RegisterPassword

    @model_validator(mode="after")
    def validate_password_change(self) -> "UserPasswordChange":
        """
        拒绝新旧密码相同

        Returns:
            已通过校验的请求

        Raises:
            ValueError: 新旧密码相同。
        """
        if self.old_password == self.new_password:
            raise ValueError("新密码不能与旧密码相同")
        return self
