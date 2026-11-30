"""用户注册、登录与公开信息结构。"""

from datetime import datetime
from typing import Annotated

from pydantic import ConfigDict, Field, StringConstraints

from app.schemas.base import ApiSchema

Username = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        pattern=r"^[A-Za-z0-9_]{3,50}$",
    ),
]

RegisterPassword = Annotated[str, Field(min_length=8, max_length=128, repr=False)]

LoginPassword = Annotated[str, Field(min_length=1, max_length=128, repr=False)]

Nickname = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]


class UserRegister(ApiSchema):
    """注册请求，不允许客户端指定用户权限或密码哈希"""

    model_config = ConfigDict(extra="forbid")

    username: Username
    password: RegisterPassword
    nickname: Nickname | None = None


class UserLogin(ApiSchema):
    """登录请求"""

    model_config = ConfigDict(extra="forbid")

    username: Username
    password: LoginPassword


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