"""收藏分页仓储的内存 SQL 验证，不连接开发 MySQL。"""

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

from app.models import News, NewsCategory, NewsFavorite, User
from app.repositories.news_favorite import NewsFavoriteRepository
from app.schemas.news import NewsListItem

AS_OF = datetime(2026, 12, 3, 12)


@pytest.fixture
def page_repository() -> Iterator[SimpleNamespace]:
    """复制表结构到内存 SQLite，用同步会话承接模拟异步调用。"""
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
    favorites = NewsFavorite.__table__.to_metadata(metadata)
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(users.insert(), [
            {"id": number, "username": f"page-test-{number}", "nickname": "测试读者",
             "password_hash": "test-only-placeholder"} for number in (1, 2, 3)
        ])
        connection.execute(categories.insert(), [
            {"id": 1, "name": "科技", "slug": "tech", "is_active": True},
            {"id": 2, "name": "停用", "slug": "inactive", "is_active": False},
            {"id": 3, "name": "财经", "slug": "finance", "is_active": True},
        ])
        rows = []
        for news_id, category_id, status, published in [
            (1, 1, "published", AS_OF - timedelta(hours=1)),
            (2, 1, "published", AS_OF - timedelta(hours=2)),
            (3, 1, "draft", AS_OF - timedelta(hours=1)),
            (4, 1, "published", AS_OF + timedelta(hours=1)),
            (5, 1, "published", None),
            (6, 2, "published", AS_OF - timedelta(hours=1)),
            (7, 1, "published", AS_OF),
            (8, 1, "archived", AS_OF - timedelta(hours=1)),
            (9, 3, "published", AS_OF - timedelta(hours=3)),
            (10, 1, "published", AS_OF),
            (11, 1, "published", AS_OF),
        ]:
            rows.append({
                "id": news_id, "title": f"分页新闻{news_id}", "description": "测试摘要",
                "content": "列表不应读取的正文", "image_url": None, "author": None,
                "category_id": category_id, "status": status, "publish_time": published,
            })
        connection.execute(news.insert(), rows)
        relations = [
            (11, 1, 1, AS_OF - timedelta(days=3)),
            (12, 1, 7, AS_OF - timedelta(days=2)),
            (13, 1, 2, AS_OF - timedelta(days=2)),
            (14, 1, 9, AS_OF - timedelta(days=4)),
            (15, 1, 3, AS_OF), (16, 1, 4, AS_OF), (17, 1, 5, AS_OF),
            (18, 1, 6, AS_OF), (19, 1, 8, AS_OF),
            (20, 2, 1, AS_OF - timedelta(days=1)), (21, 2, 11, AS_OF),
        ]
        connection.execute(favorites.insert(), [
            {"id": favorite_id, "user_id": user_id, "news_id": news_id, "created_at": created}
            for favorite_id, user_id, news_id, created in relations
        ])
    try:
        with Session(engine, autoflush=False) as real:
            session = AsyncMock(spec=AsyncSession)
            session.scalar.side_effect = real.scalar
            session.scalars.side_effect = real.scalars
            yield SimpleNamespace(
                repository=NewsFavoriteRepository(session), session=session, real=real
            )
            for name in ("add", "flush", "commit", "rollback", "close", "execute"):
                getattr(session, name).assert_not_called()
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
async def test_count_and_list_share_user_visibility_and_pagination(
    page_repository, user_id, offset, limit, expected_ids, total
) -> None:
    """执行真实 SQL，核对用户隔离、跨分类过滤、稳定分页与轻量加载。"""
    context = page_repository
    assert await context.repository.count_public_favorites(user_id=user_id, as_of=AS_OF) == total
    items = await context.repository.list_public_favorites(
        user_id=user_id, offset=offset, limit=limit, as_of=AS_OF
    )
    assert [item.id for item in items] == expected_ids
    context.session.scalar.assert_awaited_once()
    context.session.scalars.assert_awaited_once()
    for item in items:
        assert {"content", "status", "source_name", "source_url"} <= inspect(item).unloaded
        assert NewsListItem.model_validate(item).id == item.id
        with pytest.raises(InvalidRequestError):
            _ = item.content
    # 过滤只影响可见结果，不删除隐藏新闻的历史收藏。
    assert context.real.scalar(select(func.count()).select_from(NewsFavorite)) == 11


@pytest.mark.asyncio
async def test_as_of_controls_both_count_and_list(page_repository) -> None:
    """时间推进后，定时新闻同时进入计数与列表。"""
    later = AS_OF + timedelta(hours=2)
    repository = page_repository.repository
    assert await repository.count_public_favorites(user_id=1, as_of=later) == 5
    items = await repository.list_public_favorites(user_id=1, offset=0, limit=20, as_of=later)
    assert [item.id for item in items] == [4, 2, 7, 1, 9]


@pytest.mark.asyncio
async def test_disabled_category_disappears_from_count_and_list(page_repository) -> None:
    """分类停用后，两种查询都只保留其他启用分类的收藏。"""
    category = page_repository.real.get(NewsCategory, 1)
    category.is_active = False
    page_repository.real.flush()
    repository = page_repository.repository
    assert await repository.count_public_favorites(user_id=1, as_of=AS_OF) == 1
    items = await repository.list_public_favorites(user_id=1, offset=0, limit=20, as_of=AS_OF)
    assert [item.id for item in items] == [9]


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["count", "list"])
async def test_query_errors_propagate(page_repository, operation) -> None:
    """查询失败原样上抛，不返回伪造的零条记录或空页。"""
    error = RuntimeError("模拟分页查询故障")
    repository = page_repository.repository
    if operation == "count":
        page_repository.session.scalar.side_effect = error
        coroutine = repository.count_public_favorites(user_id=1, as_of=AS_OF)
    else:
        page_repository.session.scalars.side_effect = error
        coroutine = repository.list_public_favorites(user_id=1, offset=0, limit=2, as_of=AS_OF)
    with pytest.raises(RuntimeError) as captured:
        await coroutine
    assert captured.value is error


@pytest.mark.asyncio
async def test_statements_compile_for_mysql(page_repository) -> None:
    """额外检查 MySQL 方言编译，不声称已在真实 MySQL 执行。"""
    repository = page_repository.repository
    await repository.count_public_favorites(user_id=1, as_of=AS_OF)
    await repository.list_public_favorites(user_id=1, offset=2, limit=2, as_of=AS_OF)
    count_statement = page_repository.session.scalar.await_args.args[0]
    list_statement = page_repository.session.scalars.await_args.args[0]
    dialect = mysql.dialect()
    count_sql = str(count_statement.compile(dialect=dialect))
    list_sql = str(list_statement.compile(dialect=dialect))
    assert "count(news_favorites.id)" in count_sql
    assert "JOIN news ON" in count_sql and "JOIN news_categories ON" in count_sql
    assert "ORDER BY news_favorites.created_at DESC, news_favorites.id DESC" in list_sql
    assert "LIMIT" in list_sql
    assert "news.content" not in list_sql.split("FROM")[0]
