"""密码哈希与 JWT 访问令牌工具"""

"""
这个文件是认证系统的核心工具层，封装了两件事：密码哈希（用户密码如何存、如何验证）；
JWT访问令牌（登录后发的令牌如何生成、如何解析）。

密码方向：hash_password() → 存库；verify_password() → 登录时验证
令牌方向：create_access_token() → 签发；decode_access_token() → 每次请求验证
"""

from datetime import UTC, datetime, timedelta  # 处理时间戳
from typing import Any

import jwt  # 即 PyJWT，负责编解码令牌
from pwdlib import PasswordHash

from app.core.config import settings

password_hash = PasswordHash.recommended()   # 创建哈希器实例


# 注册/改密码时，把明文密码变成 Argon2 哈希字符串（自带随机salt， 同一密码每次哈希结果都不同）
def hash_password(password: str) -> str:
    """生成密码哈希。"""

    return password_hash.hash(password)


# 登录时候调用，pwdlib 会从哈希串中解析出 salt 和参数，重新计算并与存储值比对，返回 bool。
def verify_password(plain_password: str, hashed_password: str) -> bool:
    """验证明文密码是否匹配哈希。"""

    return password_hash.verify(plain_password, hashed_password)


# 签发令牌
def create_access_token(
    subject: str,  # 令牌的主体，通常传用户ID
    expires_delta: timedelta | None = None,  # 可选覆盖过期时长,默认1天
) -> str:
    """创建 JWT 访问令牌"""
    now = datetime.now(UTC)  # 取带时区的当前 UTC 时间（用本地时间会报错或者时区错乱）
    # 算出过期时刻
    expires_at = now + (
        expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    )
    # payload 三个标准声明
    payload = {"sub": subject, "iat": now, "exp": expires_at}
    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


# 解析验证令牌
def decode_access_token(token: str) -> dict[str, Any]:
    """解析并验证 JWT 访问令牌"""
    return jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
