"""NewsMind FastAPI 应用入口"""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.core.config import settings
from app.core.database import check_database, close_database

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    管理应用启动和关闭流程

    Args:
        app: 当前 FastAPI应用

    Yields:
        应用运行控制权
    """
    await check_database()

    try:
        yield
    finally:
        await close_database()

app = FastAPI(
    title = settings.app_name,
    version = "0.01.0",
    debug = settings.debug,
    lifespan = lifespan,
)

@app.get("/api/health", tags = ["system"])
async def health_check() -> dict[str, str]:
    """
    返回服务健康状态

    Returns:
        应用和数据库状态
    """
    return {
        "status": "ok",
        "service": settings.app_name,
        "database": "ok",
    }
