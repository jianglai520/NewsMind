"""浏览历史分页仓储的内存 SQL 测试，不连接开发 MySQL。"""

from collections.abc import Iterator
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import MetaData, Text, create_engine, event, func, inspect, select
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from app.models import News, NewsCategory, NewsHistory, User
from app.repositories.news_history import NewsHistoryRepository
from app.schemas.news import NewsListItem

AS_OF = datetime(2026, 12, 6, 12)


@pytest.fixture
def history_page_repository() -> Iterator[SimpleNamespace]:
    """复制表结构到内存 SQLite，只让被测仓储执行查询语句。"""
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record) -> None:
        """启用临时数据库外键。"""
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    metadata = MetaData()
    users = User.__table__.to_metadata(metadata)
    categories = NewsCategory.__table__.to_metadata(metadata)
    news = News.__table__.to_metadata(metadata)
    news.c.content.type = Text()
    histories = NewsHistory.__table__.to_metadata(metadata)
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(users.insert(), [
            {"id": number, "username": f"history-page-{number}", "nickname": "测试读者",
             "password_hash": "test-only-placeholder"} for number in (1, 2, 3)
        ])
        connection.execute(categories.insert(), [
            {"id": 1, "name": "科技", "slug": "tech", "is_active": True},
            {"id": 2, "name": "停用", "slug": "inactive", "is_active": False},
            {"id": 3, "name": "财经", "slug": "finance", "is_active": True},
        ])
        rows = []
        for news_id, category_id, status, published in [
            (1, 1, "published", AS_OF - timedelta(hours = 1)),
            (2, 1, "published", AS_OF - timedelta(hours = 2)),
            (3, 1, "draft", AS_OF - timedelta(hours = 1)),
            (4, 1, "published", AS_OF + timedelta(hours = 1)),
            (5, 1, "published", None),
            (6, 2, "published", AS_OF - timedelta(hours = 1)),
            (7, 1, "published", AS_OF),
            (8, 1, "archived", AS_OF - timedelta(hours = 1)),
            (9, 3, "published", AS_OF - timedelta(hours = 3)),
            (10, 1, "published", AS_OF),
            (11, 1, "published", AS_OF),
        ]:
            rows.append({
                "id": news_id, "title": f"历史新闻{news_id}", "description": "测试摘要",
                "content": "列表不应读取的正文", "image_url": None, "author": None,
                "category_id": category_id, "status": status, "publish_time": published,
            })
        connection.execute(news.insert(), rows)
        relations = [
            (11, 1, 1, AS_OF - timedelta(days = 3)),
            (12, 1, 7, AS_OF - timedelta(days = 2)),
            (13, 1, 2, AS_OF - timedelta(days = 2)),
            (14, 1, 9, AS_OF - timedelta(days = 4)),
            (15, 1, 3, AS_OF), (16, 1, 4, AS_OF), (17, 1, 5, AS_OF),
            (18, 1, 6, AS_OF), (19, 1, 8, AS_OF),
            (20, 2, 1, AS_OF - timedelta(days = 1)), (21, 2, 11, AS_OF),
        ]
        connection.execute(histories.insert(), [
            {"id": history_id, "user_id": user_id, "news_id": news_id, "last_viewed_at": viewed}
            for history_id, user_id, news_id, viewed in relations
        ])
    try:
        with Session(engine, autoflush = False) as real:
            session = AsyncMock(spec = AsyncSession)
            session.scalar.side_effect = real.scalar
            session.execute.side_effect = real.execute
            yield SimpleNamespace(
                repository = NewsHistoryRepository(session), session = session, real = real,
            )
            for name in ("add", "flush", "commit", "rollback", "close", "scalars"):
                getattr(session, name).assert_not_called()
            for method in (session.scalar, session.execute):
                for awaited in method.await_args_list:
                    assert isinstance(awaited.args[0], Select)
    finally:
        engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(("user_id", "offset", "limit", "expected_ids", "total"), [
    (1, 0, 2, [2, 7], 4),
    (1, 2, 2, [1, 9], 4),
    (1, 4, 2, [], 4),
    (1, 0, 20, [2, 7, 1, 9], 4),
    (2, 0, 20, [11, 1], 2),
    (3, 0, 20, [], 0),
    (999, 0, 20, [], 0),
])
async def test_count_and_page_share_user_and_visibility(
    history_page_repository, user_id, offset, limit, expected_ids, total,
) -> None:
    """核对用户隔离、公开过滤、跨分类、稳定分页和时间字段。"""
    context = history_page_repository
    assert await context.repository.count_public_history(user_id = user_id, as_of = AS_OF) == total
    rows = await context.repository.list_public_history(
        user_id = user_id, offset = offset, limit = limit, as_of = AS_OF,
    )
    assert [news.id for news, viewed_at in rows] == expected_ids
    context.session.scalar.assert_awaited_once()
    context.session.execute.assert_awaited_once()
    for news, viewed_at in rows:
        assert isinstance(viewed_at, datetime) and viewed_at.tzinfo is None
        stored = context.real.scalar(select(NewsHistory.last_viewed_at).where(
            NewsHistory.user_id == user_id, NewsHistory.news_id == news.id,
        ))
        assert viewed_at == stored
        assert {"content", "status", "source_name", "source_url"} <= inspect(news).unloaded
        assert NewsListItem.model_validate(news).id == news.id
        with pytest.raises(InvalidRequestError):
            _ = news.content
    assert context.real.scalar(select(func.count()).select_from(NewsHistory)) == 11


@pytest.mark.asyncio
async def test_later_as_of_includes_scheduled_news(history_page_repository) -> None:
    """定时新闻到达发布时间后同时进入计数和列表。"""
    repository = history_page_repository.repository
    later = AS_OF + timedelta(hours = 2)
    assert await repository.count_public_history(user_id = 1, as_of = later) == 5
    rows = await repository.list_public_history(user_id = 1, offset = 0, limit = 20, as_of = later)
    assert [news.id for news, viewed_at in rows] == [4, 2, 7, 1, 9]


@pytest.mark.asyncio
async def test_hiding_news_filters_history_without_deleting_it(history_page_repository) -> None:
    """新闻隐藏后不出现在列表，历史关系仍然保留。"""
    context = history_page_repository
    news = context.real.get(News, 2)
    news.status = "archived"
    context.real.flush()
    assert await context.repository.count_public_history(user_id = 1, as_of = AS_OF) == 3
    rows = await context.repository.list_public_history(user_id = 1, offset = 0, limit = 20, as_of = AS_OF)
    assert [item.id for item, viewed_at in rows] == [7, 1, 9]
    assert context.real.scalar(select(func.count()).select_from(NewsHistory)) == 11


@pytest.mark.asyncio
async def test_disabled_category_filters_count_and_page(history_page_repository) -> None:
    """分类停用后，两种查询都只保留其他启用分类的历史。"""
    context = history_page_repository
    category = context.real.get(NewsCategory, 1)
    category.is_active = False
    context.real.flush()
    assert await context.repository.count_public_history(user_id = 1, as_of = AS_OF) == 1
    rows = await context.repository.list_public_history(user_id = 1, offset = 0, limit = 20, as_of = AS_OF)
    assert [news.id for news, viewed_at in rows] == [9]


@pytest.mark.asyncio
async def test_newer_view_moves_existing_history_to_top(history_page_repository) -> None:
    """仅在内存库模拟时间更新，确认列表按最近浏览而非新闻发布时间排序。"""
    context = history_page_repository
    history = context.real.get(NewsHistory, 14)
    history.last_viewed_at = AS_OF
    context.real.flush()
    rows = await context.repository.list_public_history(user_id = 1, offset = 0, limit = 20, as_of = AS_OF)
    assert [news.id for news, viewed_at in rows] == [9, 2, 7, 1]
    assert rows[0][1] == AS_OF
    assert context.real.scalar(select(func.count()).select_from(NewsHistory)) == 11


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["count", "list"])
async def test_query_failure_propagates(history_page_repository, operation) -> None:
    """查询异常原样上抛，不能伪装零记录或空列表。"""
    context = history_page_repository
    error = RuntimeError("模拟浏览历史分页故障")
    if operation == "count":
        context.session.scalar.side_effect = error
        coroutine = context.repository.count_public_history(user_id = 1, as_of = AS_OF)
    else:
        context.session.execute.side_effect = error
        coroutine = context.repository.list_public_history(user_id = 1, offset = 0, limit = 2, as_of = AS_OF)
    with pytest.raises(RuntimeError) as captured:
        await coroutine
    assert captured.value is error


@pytest.mark.asyncio
async def test_statements_compile_for_mysql(history_page_repository) -> None:
    """检查 MySQL 方言编译，不声称在真实 MySQL 执行过分页。"""
    context = history_page_repository
    await context.repository.count_public_history(user_id = 1, as_of = AS_OF)
    await context.repository.list_public_history(user_id = 1, offset = 2, limit = 2, as_of = AS_OF)
    count_statement = context.session.scalar.await_args.args[0]
    list_statement = context.session.execute.await_args.args[0]
    count_sql = str(count_statement.compile(dialect = mysql.dialect()))
    list_sql = str(list_statement.compile(dialect = mysql.dialect()))
    assert "count(news_histories.id)" in count_sql
    for sql in (count_sql, list_sql):
        assert "JOIN news ON" in sql and "JOIN news_categories ON" in sql
        assert "news_histories.user_id =" in sql
    assert "ORDER BY news_histories.last_viewed_at DESC, news_histories.id DESC" in list_sql
    assert "LIMIT" in list_sql
    projection = list_sql.split("FROM")[0]
    assert "news_histories.last_viewed_at" in projection
    assert "news.content" not in projection