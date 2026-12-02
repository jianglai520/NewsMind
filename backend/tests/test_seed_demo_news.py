"""演示种子的隔离测试，不连接开发 MySQL。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import MetaData, Text, create_engine, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.news import News, NewsCategory
from app.repositories.news import NewsRepository
from app.scripts.seed_demo_news import DEMO_PREFIX, build_demo_news, seed_demo_news

AS_OF = datetime(2026, 12, 2, 12)


@pytest.fixture
def seed_session() -> Iterator[tuple[AsyncMock, Session]]:
    """复制表定义到内存库，通过模拟异步会话执行真实 SQL。"""
    engine = create_engine("sqlite:///:memory:")
    metadata = MetaData()
    NewsCategory.__table__.to_metadata(metadata)
    news_table = News.__table__.to_metadata(metadata)
    news_table.c.content.type = Text()
    metadata.create_all(engine)
    try:
        with Session(engine, autoflush=False) as real:
            session = AsyncMock(spec=AsyncSession)
            session.scalar.side_effect = real.scalar
            session.scalars.side_effect = real.scalars
            session.add.side_effect = real.add
            session.flush.side_effect = real.flush
            yield session, real
    finally:
        engine.dispose()


def test_demo_rows_have_unique_markers_and_correct_categories() -> None:
    """纯构造函数生成十七条演示新闻，不固定数据库主键。"""
    rows = build_demo_news(public_category_id=51, hidden_category_id=52, as_of=AS_OF)
    assert len(rows) == 17
    assert len({row.source_url for _, row in rows}) == 17
    assert all(row.id is None for _, row in rows)
    assert all(row.publish_time is None or row.publish_time.tzinfo is None for _, row in rows)
    assert dict(rows)["inactive-category"].category_id == 52
    assert all(row.category_id == 51 for key, row in rows if key != "inactive-category")


@pytest.mark.asyncio
async def test_demo_seed_repeats_without_duplicates_or_time_changes(seed_session) -> None:
    """串行重复执行不新增、不重置时间，也不擅自提交事务。"""
    session, real = seed_session
    first = await seed_demo_news(session, as_of=AS_OF)
    original_times = list(real.execute(select(News.id, News.publish_time)).all())
    second = await seed_demo_news(session, as_of=AS_OF + timedelta(days=1))
    assert (first.created, first.skipped) == (17, 0)
    assert (second.created, second.skipped) == (0, 17)
    assert first.news_ids == second.news_ids
    assert original_times == list(real.execute(select(News.id, News.publish_time)).all())
    assert real.scalar(select(func.count()).select_from(News)) == 17
    assert real.scalar(select(func.count()).select_from(NewsCategory)) == 2
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_demo_seed_obeys_real_public_query_rules(seed_session) -> None:
    """真实查询只返回十二条公开新闻，其余五条详情不可见。"""
    session, _ = seed_session
    result = await seed_demo_news(session, as_of=AS_OF)
    repository = NewsRepository(session)
    assert await repository.count_public_news(
        category_id=result.public_category_id, as_of=AS_OF
    ) == 12
    assert await repository.count_public_news(
        category_id=result.hidden_category_id, as_of=AS_OF
    ) == 0
    assert len(await repository.list_active_categories()) == 1
    for key, news_id in result.news_ids:
        detail = await repository.get_public_news_by_id(news_id=news_id, as_of=AS_OF)
        assert (detail is not None) == key.startswith("public-")


@pytest.mark.asyncio
async def test_demo_seed_preserves_existing_news_edits(seed_session) -> None:
    """已存在演示新闻的正文、状态和浏览量不会被种子重置。"""
    session, real = seed_session
    result = await seed_demo_news(session, as_of=AS_OF)
    news = real.get(News, dict(result.news_ids)["public-01"])
    news.content = "人工修改的正文"
    news.status = "draft"
    news.views = 95
    real.flush()
    repeated = await seed_demo_news(session, as_of=AS_OF)
    assert repeated.created == 0
    assert (news.content, news.status, news.views) == ("人工修改的正文", "draft", 95)


@pytest.mark.asyncio
@pytest.mark.parametrize("conflict", ["duplicate", "owner", "category"])
async def test_demo_seed_rejects_marker_conflicts(seed_session, conflict: str) -> None:
    """重复标记、所有者冲突和专用分类冲突均需人工处理。"""
    session, real = seed_session
    result = await seed_demo_news(session, as_of=AS_OF)
    news = real.get(News, dict(result.news_ids)["public-01"])
    if conflict == "duplicate":
        real.add(
            News(
                title="重复标记", content="保留供人工处理", category_id=news.category_id,
                source_url=f"{DEMO_PREFIX}public-01",
            )
        )
    elif conflict == "owner":
        news.author = "其他来源"
    else:
        category = real.get(NewsCategory, result.public_category_id)
        category.is_active = False
    real.flush()
    with pytest.raises(RuntimeError):
        await seed_demo_news(session, as_of=AS_OF)
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_demo_seed_does_not_touch_normal_categories(seed_session) -> None:
    """专用演示分类不影响已有真实分类的名称和启用状态。"""
    session, real = seed_session
    category = NewsCategory(name="科技", slug="technology", is_active=False, sort_order=7)
    real.add(category)
    real.flush()
    await seed_demo_news(session, as_of=AS_OF)
    assert (category.name, category.is_active, category.sort_order) == ("科技", False, 7)


@pytest.mark.asyncio
async def test_demo_seed_rejects_aware_time_before_writing(seed_session) -> None:
    """时间约定错误应在任何数据库操作之前失败。"""
    session, _ = seed_session
    with pytest.raises(ValueError):
        await seed_demo_news(session, as_of=AS_OF.replace(tzinfo=UTC))
    session.add.assert_not_called()
    session.scalar.assert_not_called()
