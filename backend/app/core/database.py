"""异步数据库连接模块"""
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

# 创建 engine 和 session 工厂
async_engine = create_async_engine(
    settings.database_url,
    echo = settings.debug,  # debug 模式打印 SQL
    pool_pre_ping = True,  # 取连接前先 ping，剔除失效连接
)

async_session_factory = async_sessionmaker(
    bind = async_engine,
    class_ = AsyncSession,
    autoflush = False,  # 不自动 flush
    expire_on_commit = False,    # commit后对象属性不过期
)


# 请求级会话依赖
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    为请求提供异步数据库会话

    Yields:
        当前请求使用的数据库会话
    """
    async with async_session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise

async def check_database() -> None:
    """检查数据库连接是否正常。"""
    async with async_engine.connect() as connection:
        await connection.execute(text("SELECT 1"))   # 探活语句

async def close_database() -> None:
    """释放数据库连接池"""
    await async_engine.dispose()