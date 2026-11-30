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

from pydantic import ConfigDict, Field, StringConstraints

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
