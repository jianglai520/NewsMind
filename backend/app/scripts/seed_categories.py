"""初始化默认新闻分类"""

import asyncio

from sqlalchemy import select

from app.core.database import async_engine, async_session_factory
from app.models.news import NewsCategory

DEFAULT_CATEGORIES: tuple[tuple[str, str, int], ...] = (
    ("头条", "headline", 1),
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

    async with async_session_factory() as session, session.begin():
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
    asyncio.run(main())
