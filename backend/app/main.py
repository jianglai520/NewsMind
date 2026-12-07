"""NewsMind FastAPI 应用入口（启动点）"""

from collections.abc import AsyncGenerator  # 异步生成器
from contextlib import asynccontextmanager  # 把一个异步生成器函数转换成异步上下文管理器

from fastapi import FastAPI  # 导入FastAPI框架的核心类 FastAPI，后续用它实例化对象 app
from sqlalchemy.exc import SQLAlchemyError

from app.api.news import router as news_router
from app.api.news_favorite import router as news_favorite_router
from app.api.news_history import router as news_history_router
from app.api.user import router as user_router

# 导入项目内部模块
from app.core.config import settings
from app.core.database import check_database, close_database
from app.core.exception_handlers import register_exception_handlers


@asynccontextmanager  # 装饰器，装饰下面的 lifespan函数，让它变成一个异步上下文管理器
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    管理应用启动和关闭流程

    Args:
        app: 当前 FastAPI应用

    Yields:
        应用运行控制权
    """
    await check_database()  # 启动时候检查数据库，连接失败，应用启动失败（Fail-Fast）

    try:
        yield
    finally:
        await close_database()  # 异步关闭数据库连接池，释放资源


"""
关于为啥用 lifespan 而不是旧的 @app.on_event("startup")?
老的写法把启动和关闭拆成两个装饰器，状态要靠全局变量传; 
lifespan用一个异步上下文管理器统一管理启动 + 关闭，状态放函数局部变量即可，更加清晰、安全，也可以有效避免“关闭逻辑漏写”的问题。
"""

# 创建 FastAPI应用实例
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    debug=settings.debug,
    lifespan=lifespan,
)

register_exception_handlers(app)

# 挂载路由
app.include_router(user_router)
app.include_router(news_router)
app.include_router(news_favorite_router)
app.include_router(news_history_router)


@app.get("/api/health", tags=["system"])  # 路由装饰器
async def health_check() -> dict[str, str]:  # 定义健康检查函数
    """
    返回服务健康状态

    Returns:
        应用和数据库状态
    """
    # 返回 JSON 响应
    try:
        await (
            check_database()
        )  # 在启动时候已经检查，但过程中数据库有可能挂掉，所以必须实时探测依赖状态
        db_status = "ok"
    except SQLAlchemyError:
        db_status = "error"
    return {"status": "ok", "service": settings.app_name, "database": db_status}
