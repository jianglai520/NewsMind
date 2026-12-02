"""收藏 Repository 的隔离 SQL 与事务边界测试，不连接开发库。"""

from collections.abc import Iterator
from datetime import datetime
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import MetaData, Text, create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models import News, NewsCategory, NewsFavorite, User
from app.repositories.news_favorite import NewsFavoriteRepository


@pytest.fixture
def repository_context() -> Iterator[tuple[NewsFavoriteRepository, AsyncMock, Session]]:
    """以同步内存 SQL 会话承接模拟异步方法，不新增异步驱动依赖。"""
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record) -> None:
        """启用 SQLite 外键验证。"""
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
            {"id": number, "username": f"test-{number}", "nickname": "测试用户",
             "password_hash": "test-only-placeholder"} for number in (1, 2)
        ])
        connection.execute(categories.insert(), {"id": 1, "name": "测试", "slug": "test"})
        connection.execute(news.insert(), [
            {"id": number, "title": f"测试新闻{number}", "content": "测试正文",
             "category_id": 1, "status": "draft"} for number in (1, 2)
        ])
        connection.execute(favorites.insert(), [
            {"user_id": user_id, "news_id": news_id, "created_at": datetime(2026, 12, 2)}
            for user_id, news_id in ((1, 1), (2, 1), (1, 2))
        ])
    try:
        with Session(engine, autoflush=False) as real:
            session = AsyncMock(spec=AsyncSession)
            session.scalar.side_effect = real.scalar
            session.execute.side_effect = real.execute
            session.add.side_effect = real.add
            session.flush.side_effect = real.flush
            yield NewsFavoriteRepository(session), session, real
            session.commit.assert_not_called()
            session.rollback.assert_not_called()
            session.close.assert_not_called()
    finally:
        engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(("user_id", "news_id", "exists"), [
    (1, 1, True), (2, 1, True), (2, 2, False), (999, 1, False)
])
async def test_get_is_scoped_to_user_and_news(repository_context, user_id, news_id, exists) -> None:
    """真实执行 SQL，按两个条件定位关系，草稿新闻的关系仍可查询。"""
    repository, session, _ = repository_context
    result = await repository.get_by_user_and_news(user_id=user_id, news_id=news_id)
    assert (result is not None) is exists
    if exists:
        assert (result.user_id, result.news_id) == (user_id, news_id)
    session.scalar.assert_awaited_once()
    session.execute.assert_not_called()
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_create_flushes_without_precheck_or_commit(repository_context) -> None:
    """创建时 flush 产生主键和 UTC 无时区时间，事务仍归调用者。"""
    repository, session, real = repository_context
    favorite = await repository.create(user_id=2, news_id=2)
    assert (favorite.user_id, favorite.news_id) == (2, 2)
    assert isinstance(favorite.id, int)
    assert isinstance(favorite.created_at, datetime)
    assert favorite.created_at.tzinfo is None
    assert real.scalar(select(func.count()).select_from(NewsFavorite)) == 4
    session.scalar.assert_not_called()
    session.add.assert_called_once_with(favorite)
    session.flush.assert_awaited_once()


@pytest.mark.asyncio
async def test_create_propagates_duplicate_constraint(repository_context) -> None:
    """数据库拒绝重复关系，Repository 不把它伪装成成功。"""
    repository, _, real = repository_context
    with pytest.raises(IntegrityError), real.begin_nested():
        await repository.create(user_id=1, news_id=1)
    assert real.scalar(select(func.count()).select_from(NewsFavorite)) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(("user_id", "news_id"), [(999, 1), (1, 999)])
async def test_create_propagates_foreign_key_failure(repository_context, user_id, news_id) -> None:
    """不存在的父记录由数据库外键拒绝，不吞异常、不自行回滚。"""
    repository, _, real = repository_context
    with pytest.raises(IntegrityError), real.begin_nested():
        await repository.create(user_id=user_id, news_id=news_id)


@pytest.mark.asyncio
async def test_delete_is_user_scoped_and_repeatable(repository_context) -> None:
    """只删除当前用户指定新闻的收藏，其他用户与其他新闻不受影响。"""
    repository, session, real = repository_context
    assert await repository.delete_by_user_and_news(user_id=1, news_id=1) is True
    assert await repository.delete_by_user_and_news(user_id=1, news_id=1) is False
    remaining = set(real.execute(select(NewsFavorite.user_id, NewsFavorite.news_id)).all())
    assert remaining == {(2, 1), (1, 2)}
    assert session.execute.await_count == 2
    session.scalar.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("user_id", "news_id"), [(2, 2), (999, 1)])
async def test_delete_missing_relationship_is_noop(repository_context, user_id, news_id) -> None:
    """没有匹配关系时返回 False，不误删其他关系。"""
    repository, _, real = repository_context
    assert await repository.delete_by_user_and_news(user_id=user_id, news_id=news_id) is False
    assert real.scalar(select(func.count()).select_from(NewsFavorite)) == 3


@pytest.mark.asyncio
async def test_delete_does_not_require_public_news(repository_context) -> None:
    """草稿也允许删除已有收藏，新闻可见性不应阻止取消。"""
    repository, _, real = repository_context
    assert real.get(News, 1).status == "draft"
    assert await repository.delete_by_user_and_news(user_id=1, news_id=1) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["get", "create", "delete"])
async def test_database_failure_is_not_swallowed(repository_context, operation) -> None:
    """底层故障原样上抛，事务与会话生命周期交给上层。"""
    repository, session, _ = repository_context
    error = RuntimeError("模拟数据库故障")
    if operation == "get":
        session.scalar.side_effect = error
        method = repository.get_by_user_and_news
    elif operation == "create":
        session.flush.side_effect = error
        method = repository.create
    else:
        session.execute.side_effect = error
        method = repository.delete_by_user_and_news
    with pytest.raises(RuntimeError) as captured:
        await method(user_id=2, news_id=2)
    assert captured.value is error
