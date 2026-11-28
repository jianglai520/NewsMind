"""异步数据库连接模块"""

from collections.abc import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from app.core.config import settings

async_engine = create_async_engine(
    settings.database_url,
    echo = settings.debug,
    pool_pre_ping = True,
)

async_session_factory = async_sessionmaker(
    bind = async_engine,
    class_ = AsyncSession,
    autoflush = False,
    expire_on_commit = False,
)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    为请求提供异步数据库会话

    Yields:
        当前请求使用的数据库会话
    """
    async with async_session_factory() as session:
        yield session

async def check_database() -> None:
    """检查数据库连接是否正常。"""
    async with async_engine.connect() as connection:
        await connection.execute(text("SELECT 1"))

async def close_database() -> None:
    """释放数据库连接池"""
    await async_engine.dispose()