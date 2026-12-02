"""初始化默认新闻分类"""

# 简单来讲：这是一个数据库种子脚本（seeding script），把8个默认新闻分类“安全地”写入数据库，重复运行也不会报错 -- 幂等性
import asyncio  # 驱动异步入口

from sqlalchemy import select  # SQLAlchemy 地函数式查询构造器

from app.core.database import async_engine, async_session_factory  # 异步引擎和会话工厂
from app.models.news import NewsCategory

DEFAULT_CATEGORIES: tuple[tuple[str, str, int], ...] = (  # ,...表示可变长度
    ("头条", "headline", 1),  # (name, slug, sort_order) 三元组，分别表示 显式名、唯一标识、排序号
    ("社会", "society", 2),
    ("国内", "domestic", 3),
    ("国际", "international", 4),
    ("娱乐", "entertainment", 5),
    ("体育", "sports", 6),
    ("科技", "technology", 7),
    ("财经", "finance", 8),
)


async def seed_categories() -> None:
    """创建或同步默认新闻分类"""
    created_count = 0
    synchronized_count = 0

    # 一行里同时进入两个上下文管理器（会话 + 事务组合）
    # async_session_factory() 创建 AsyncSession，推出时自动 close()
    # session.begin() 开启事务，退出时自动 commit；若抛出异常则自动 rollback
    async with async_session_factory() as session, session.begin():
        # 对每个分类进行 “查-判-写”
        for name, slug, sort_order in DEFAULT_CATEGORIES:
            category = await session.scalar(
                select(NewsCategory).where(NewsCategory.slug == slug)
            )

            if category is None:
                session.add(
                    NewsCategory(
                        name=name,
                        slug=slug,
                        sort_order=sort_order,
                        is_active=True,
                    )
                )
                created_count += 1
                continue

            category.name = name
            category.sort_order = sort_order
            category.is_active = True
            synchronized_count += 1

    print(f"新闻分类初始化完成：新增 {created_count}个，同步 {synchronized_count}个。")


async def show_categories() -> None:
    """输出当前新闻分类，供本地验收"""

    async with async_session_factory() as session:
        categories = (
            await session.scalars(
                select(NewsCategory).order_by(NewsCategory.sort_order)
            )
        ).all()

        for category in categories:
            print(
                category.id,
                category.name,
                category.slug,
                category.sort_order,
                category.is_active,
            )


async def main() -> None:
    """执行分类初始化并释放数据库连接池"""
    try:
        await seed_categories()
        await show_categories()
    finally:
        await async_engine.dispose()


if __name__ == "__main__":
    # 注意： main()是async def 定义的协程函数，协程不能像普通函数那样直接调用执行，必须交给一个事件循环去驱动
    asyncio.run(main())
