"""仅供本地开发的演示新闻种子，不覆盖已有新闻。"""

import argparse
import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_engine, async_session_factory
from app.models.news import News, NewsCategory

DEMO_PREFIX = "https://example.invalid/newsmind-demo/v1/"
DEMO_AUTHOR = "NewsMind 演示脚本"


@dataclass(frozen=True)
class DemoSeedResult:
    """事务提交后用于人工验收的种子执行结果。"""

    public_category_id: int
    hidden_category_id: int
    created: int
    skipped: int
    news_ids: tuple[tuple[str, int], ...]


async def get_demo_category(
    session: AsyncSession, *, slug: str, name: str, active: bool, order: int
) -> NewsCategory:
    """获取或创建专用分类，遇到标记冲突时拒绝覆盖。"""
    category = await session.scalar(
        select(NewsCategory).where(NewsCategory.slug == slug)
    )
    if category is None:
        category = NewsCategory(
            name=name, slug=slug, is_active=active, sort_order=order
        )
        session.add(category)
        await session.flush()
    elif category.name != name or category.is_active != active:
        raise RuntimeError("演示分类配置冲突，请人工检查，不会自动覆盖。")
    return category


def build_demo_news(
    *, public_category_id: int, hidden_category_id: int, as_of: datetime
) -> list[tuple[str, News]]:
    """构造十二条公开新闻和五条不可见新闻，不访问数据库。"""
    past = as_of - timedelta(days=1)
    specs = [
        (f"public-{number:02}", "published", past - timedelta(minutes=number))
        for number in range(1, 13)
    ]
    specs.extend(
        [
            ("draft", "draft", past),
            ("future", "published", as_of + timedelta(days=3650)),
            ("no-time", "published", None),
            ("archived", "archived", past),
            ("inactive-category", "published", past),
        ]
    )
    rows = []
    for key, status, publish_time in specs:
        category_id = (
            hidden_category_id if key == "inactive-category" else public_category_id
        )
        news = News(
            title=f"[NewsMind演示] {key}",
            description=f"仅用于本地验收：{key}，不是实际新闻。",
            content=(
                f"这是一条 NewsMind 演示新闻，场景标记为 {key}。\n\n"
                "正文用于验证详情接口、换行和来源字段，不代表真实报道。"
            ),
            author=DEMO_AUTHOR,
            image_url=None,
            source_name="NewsMind 演示数据（非真实新闻）",
            source_url=f"{DEMO_PREFIX}{key}",
            category_id=category_id,
            status=status,
            views=0,
            publish_time=publish_time,
        )
        rows.append((key, news))
    return rows


async def seed_demo_news(
    session: AsyncSession, *, as_of: datetime
) -> DemoSeedResult:
    """串行补齐缺失演示数据；事务的提交和回滚由调用者管理。"""
    if as_of.tzinfo is not None:
        raise ValueError("种子截止时间必须使用 UTC 无时区时间。")
    public = await get_demo_category(
        session, slug="newsmind-demo", name="NewsMind演示", active=True, order=900
    )
    hidden = await get_demo_category(
        session,
        slug="newsmind-demo-hidden",
        name="NewsMind隐藏演示",
        active=False,
        order=901,
    )
    created = 0
    skipped = 0
    records = []
    for key, candidate in build_demo_news(
        public_category_id=public.id, hidden_category_id=hidden.id, as_of=as_of
    ):
        matches = list(
            (
                await session.scalars(
                    select(News).where(News.source_url == candidate.source_url)
                )
            ).all()
        )
        if len(matches) > 1:
            raise RuntimeError("发现重复演示标记，已停止，不会自动删除新闻。")
        if matches:
            existing = matches[0]
            if (
                existing.author != DEMO_AUTHOR
                or existing.category_id != candidate.category_id
                or not existing.title.startswith("[NewsMind演示]")
            ):
                raise RuntimeError("演示新闻标记冲突，已停止，不会覆盖已有新闻。")
            records.append((key, existing))
            skipped += 1
        else:
            session.add(candidate)
            records.append((key, candidate))
            created += 1
    await session.flush()
    return DemoSeedResult(
        public_category_id=public.id,
        hidden_category_id=hidden.id,
        created=created,
        skipped=skipped,
        news_ids=tuple((key, news.id) for key, news in records),
    )


async def main() -> None:
    """在单一事务中写入本地演示数据，并释放连接池。"""
    try:
        if settings.app_env != "development":
            raise RuntimeError("只允许在 development 环境运行演示种子。")
        as_of = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
        async with async_session_factory() as session, session.begin():
            result = await seed_demo_news(session, as_of=as_of)
        print(f"演示新闻：新增 {result.created}，跳过 {result.skipped}。")
        print(f"公开分类 ID：{result.public_category_id}")
        print(f"停用分类 ID：{result.hidden_category_id}")
        for key, news_id in result.news_ids:
            print(f"{key}: id={news_id}")
    finally:
        await async_engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="写入本地开发演示数据")
    parser.add_argument("--confirm-development", action="store_true")
    arguments = parser.parse_args()
    if not arguments.confirm_development:
        parser.error("确认数据库为本地开发库后，添加 --confirm-development。")
    asyncio.run(main())
