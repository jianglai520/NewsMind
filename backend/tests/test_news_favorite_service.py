"""收藏 Service 的隔离事务与业务分支测试，不连接开发数据库及"""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, Mock, call

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NewsNotFoundError
from app.repositories.news import NewsRepository
from app.repositories.news_favorite import NewsFavoriteRepository
from app.services.news_favorite import NewsFavoriteService, is_duplicate_favorite


def make_integrity_error(code = 1062, message = None) -> IntegrityError:
    """模拟 aiomysql 驱动异常参数，避免使用真实数据库制造重复数据。"""
    if message is None:
        message = "Duplicate entry '1-2' for key 'news_favorites.uq_news_favorites_user_news'"
    args = () if code is None else (code, message)
    return IntegrityError("测试 SQL", {}, Exception(*args))

@pytest.fixture
def service_context():
    """模拟依赖，记录跨 Repository 与事务方法的调用顺序。"""
    session = AsyncMock(spec=AsyncSession)
    service = NewsFavoriteService(session)
    repository = AsyncMock(spec=NewsFavoriteRepository)
    news_repository = AsyncMock(spec=NewsRepository)
    service.repository = repository
    service.news_repository = news_repository
    news_repository.get_public_news_by_id.return_value = SimpleNamespace(id=2)
    repository.get_by_user_and_news.return_value = SimpleNamespace(user_id=1, news_id=2)
    timeline = Mock()
    timeline.attach_mock(news_repository.get_public_news_by_id, "public")
    timeline.attach_mock(repository.create, "create")
    timeline.attach_mock(repository.get_by_user_and_news, "get")
    timeline.attach_mock(repository.delete_by_user_and_news, "delete")
    timeline.attach_mock(session.commit, "commit")
    timeline.attach_mock(session.rollback, "rollback")
    yield service, session, repository, news_repository, timeline
    session.close.assert_not_called()


@pytest.mark.parametrize(("code", "message", "expected"), [
    (1062, "Duplicate entry 'x' for key 'uq_news_favorites_user_news'", True),
    (1062, "Duplicate entry 'x' for key 'news_favorites.uq_news_favorites_user_news'", True),
    (1062, "Duplicate entry 'x' for key `uq_news_favorites_user_news`", True),
    (1062, "Duplicate entry 'x' for key 'PRIMARY'", False),
    (1062, "Duplicate entry 'x' for key 'uq_news_favorites_user_news_other'", False),
    (1452, "Cannot add child row", False),
    (1048, "Column cannot be null", False),
    (None, "", False),
    (1062, 123, False),
])
def test_duplicate_classifier_is_conservative(code, message, expected) -> None:
    """只识别目标重复键，未知格式和其他完整性错误不伪装成功。"""
    assert is_duplicate_favorite(make_integrity_error(code, message)) is expected


def test_repositories_share_request_session() -> None:
    """两个 Repository 与 Service 使用同一个请求级会话。"""
    session = AsyncMock(spec=AsyncSession)
    service = NewsFavoriteService(session)
    assert service.repository.session is session
    assert service.news_repository.session is session


@pytest.mark.asyncio
async def test_add_checks_visibility_then_inserts_then_commits(service_context) -> None:
    """新增成功必须先检查公开性，插入后提交，再返回收藏状态。"""
    service, session, repository, news_repository, timeline = service_context
    assert await service.add_favorite(user_id=1, news_id=2) is True
    assert timeline.mock_calls == [
        call.public(news_id=2, as_of=ANY), call.create(user_id=1, news_id=2), call.commit()
    ]
    as_of = news_repository.get_public_news_by_id.await_args.kwargs["as_of"]
    assert isinstance(as_of, datetime) and as_of.tzinfo is None
    repository.get_by_user_and_news.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_add_rejects_hidden_news_before_write(service_context) -> None:
    """不可见新闻不允许新增收藏，也不执行插入。"""
    service, session, repository, news_repository, _ = service_context
    news_repository.get_public_news_by_id.return_value = None
    with pytest.raises(NewsNotFoundError):
        await service.add_favorite(user_id=1, news_id=2)
    repository.create.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_duplicate_rolls_back_before_fresh_confirmation(service_context) -> None:
    """失败会话先回滚，再重新确认公开性和当前用户关系，最后清理只读事务。"""
    service, session, repository, _, timeline = service_context
    repository.create.side_effect = make_integrity_error()
    assert await service.add_favorite(user_id=1, news_id=2) is True
    assert timeline.mock_calls == [
        call.public(news_id=2, as_of=ANY), call.create(user_id=1, news_id=2),
        call.rollback(), call.public(news_id=2, as_of=ANY),
        call.get(user_id=1, news_id=2), call.rollback(),
    ]
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_duplicate_without_matching_relationship_is_not_success(service_context) -> None:
    """目标关系无法确认时保留原始约束错误，不返回假成功。"""
    service, session, repository, _, _ = service_context
    error = make_integrity_error()
    repository.create.side_effect = error
    repository.get_by_user_and_news.return_value = None
    with pytest.raises(IntegrityError) as captured:
        await service.add_favorite(user_id=1, news_id=2)
    assert captured.value is error
    assert session.rollback.await_count == 2
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_duplicate_rechecks_hidden_news(service_context) -> None:
    """首次可见、回滚后隐藏的新闻，不能因曾有收藏关系而放行。"""
    service, session, repository, news_repository, _ = service_context
    repository.create.side_effect = make_integrity_error()
    news_repository.get_public_news_by_id.side_effect = [SimpleNamespace(id=2), None]
    with pytest.raises(NewsNotFoundError):
        await service.add_favorite(user_id=1, news_id=2)
    repository.get_by_user_and_news.assert_not_called()
    assert session.rollback.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(("code", "message"), [
    (1452, "Cannot add child row"),
    (1062, "Duplicate entry 'x' for key 'PRIMARY'"),
    (1062, "Unknown duplicate error format"),
])
async def test_unrelated_integrity_error_is_rethrown(service_context, code, message) -> None:
    """外键、其他唯一键和未知格式均回滚并上抛，不走重复收藏确认。"""
    service, session, repository, _, _ = service_context
    error = make_integrity_error(code, message)
    repository.create.side_effect = error
    with pytest.raises(IntegrityError) as captured:
        await service.add_favorite(user_id=1, news_id=2)
    assert captured.value is error
    session.rollback.assert_awaited_once()
    session.commit.assert_not_called()
    repository.get_by_user_and_news.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["public", "create", "commit"])
async def test_add_database_failure_rolls_back(service_context, step) -> None:
    """查询、插入或提交失败均不能返回收藏成功。"""
    service, session, repository, news_repository, _ = service_context
    error = RuntimeError("模拟数据库故障")
    target = {"public": news_repository.get_public_news_by_id,
              "create": repository.create, "commit": session.commit}[step]
    target.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await service.add_favorite(user_id=1, news_id=2)
    assert captured.value is error
    session.rollback.assert_awaited_once()


@pytest.mark.asyncio
async def test_confirmation_failure_also_cleans_read_transaction(service_context) -> None:
    """重复关系确认查询失败时，清理新事务并保留故障。"""
    service, session, repository, _, _ = service_context
    repository.create.side_effect = make_integrity_error()
    error = RuntimeError("模拟重复确认故障")
    repository.get_by_user_and_news.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await service.add_favorite(user_id=1, news_id=2)
    assert captured.value is error
    assert session.rollback.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("deleted", [True, False])
async def test_remove_returns_unfavorited_state_regardless_of_rowcount(service_context, deleted) -> None:
    """删除一条和删除零条都成功提交，并返回未收藏状态 False。"""
    service, session, repository, news_repository, timeline = service_context
    repository.delete_by_user_and_news.return_value = deleted
    assert await service.remove_favorite(user_id=1, news_id=2) is False
    assert timeline.mock_calls == [call.delete(user_id=1, news_id=2), call.commit()]
    news_repository.get_public_news_by_id.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["delete", "commit"])
async def test_remove_failure_rolls_back(service_context, step) -> None:
    """取消时删除或提交失败，不能把错误当作未收藏成功。"""
    service, session, repository, _, _ = service_context
    error = RuntimeError("模拟取消收藏故障")
    target = repository.delete_by_user_and_news if step == "delete" else session.commit
    target.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await service.remove_favorite(user_id=1, news_id=2)
    assert captured.value is error
    session.rollback.assert_awaited_once()