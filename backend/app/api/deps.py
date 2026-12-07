"""请求级业务服务依赖。"""

from typing import Annotated

import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import AuthenticationRequiredError
from app.core.security import decode_access_token
from app.models.user import User
from app.repositories.user import UserRepository
from app.services.news import NewsService
from app.services.news_favorite import NewsFavoriteService
from app.services.news_history import NewsHistoryService
from app.services.user import UserService

bearer_schema = HTTPBearer(auto_error=False)


def get_user_service(session: Annotated[AsyncSession, Depends(get_db)]) -> UserService:
    """
    为请求构建用户服务

    Args:
        session: get_db 管理的请求级会话

    Returns:
        使用当前会话的用户服务
    """
    return UserService(session)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_schema)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """
    校验访问令牌并查询当前有效用户

    Args:
        credentials: 从请求头提取的 Bearer 凭据
        session: 当前请求的数据库会话

    Returns:
        存在且启用的用户。

    Raises:
        AuthenticationRequiredError: 令牌或对应用户不可用
    """
    if credentials is None:
        raise AuthenticationRequiredError()
    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.InvalidTokenError as exc:
        raise AuthenticationRequiredError() from exc

    subject = payload["sub"]
    if (
        not isinstance(subject, str)
        or not subject.isascii()
        or not subject.isdecimal()
        or len(subject) > 10
        or not 1 <= int(subject) <= 2_147_483_647
    ):
        raise AuthenticationRequiredError()

    version = payload["ver"]
    if type(version) is not int or version < 0:
        raise AuthenticationRequiredError

    user = await UserRepository(session).get_by_id(int(subject))
    if user is None or not user.is_active or user.token_version != version:
        raise AuthenticationRequiredError()
    return user


def get_news_service(session: Annotated[AsyncSession, Depends(get_db)]) -> NewsService:
    """
    为当前请求创建新闻服务。

    Args:
        session: get_db 管理的当前请求会话。

    Returns:
        使用当前会话的新闻服务。
    """
    return NewsService(session)

def get_news_favorite_service(
        session: Annotated[AsyncSession, Depends(get_db)],
) -> NewsFavoriteService:
    """
    为当前请求构造收藏服务。

    Args:
        session: get_db 提供的当前请求会话。

    Returns:
        共享当前请求会话的收藏服务。
    """
    return NewsFavoriteService(session)

def get_news_history_service(
        session: Annotated[AsyncSession, Depends(get_db)],
) -> NewsHistoryService:
    """
    为当前请求创建浏览历史服务。

    Args:
        session: get_db 管理的当前请求会话。

    Returns:
        共享当前请求会话的浏览历史记录。
    """
    return NewsHistoryService(session)