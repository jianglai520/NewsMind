"""浏览历史 Service 的业务顺序与事务测试，不连接开发数据库。"""

from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, Mock, call

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NewsNotFoundError
from app.repositories.news import NewsRepository
from app.repositories.news_history import NewsHistoryRepository
from app.services.news_history import NewsHistoryService


@pytest.fixture
def history_service() -> Iterator[SimpleNamespace]:
    """模拟共享会话与仓储，记录跨对象的调用顺序。"""
    session = AsyncMock(spec = AsyncSession)
    service = NewsHistoryService(session)
    repository = AsyncMock(spec = NewsHistoryRepository)
    news_repository = AsyncMock(spec = NewsRepository)
    service.repository = repository
    service.news_repository = news_repository
    repository.record_view.return_value = None
    news_repository.get_public_news_by_id.return_value = SimpleNamespace(id = 2)
    timeline = Mock()
    timeline.attach_mock(news_repository.get_public_news_by_id, "public")
    timeline.attach_mock(repository.record_view, "record")
    timeline.attach_mock(session.commit, "commit")
    timeline.attach_mock(session.rollback, "rollback")
    yield SimpleNamespace(
        service = service, session = session, repository = repository,
        news_repository = news_repository, timeline = timeline,
    )
    session.close.assert_not_called()
    session.add.assert_not_called()
    session.flush.assert_not_called()

def test_repositories_share_request_session() -> None:
    """业务层与两个仓储使用同一个请求独占会话。"""
    session = AsyncMock(spec = AsyncSession)
    service = NewsHistoryService(session)
    assert service.session is session
    assert service.repository.session is session
    assert service.news_repository.session is session

@pytest.mark.asyncio
async def test_record_checks_visibility_then_writes_then_commits(history_service) -> None:
    """公用一个 UTC 无时区时间，成功提交才完成，不依赖仓储返回真值。"""
    context = history_service
    before = datetime.now(UTC).replace(tzinfo = None)
    result = await context.service.record_view(user_id = 42, news_id = 2)
    after = datetime.now(UTC).replace(tzinfo = None)
    assert result is None
    assert context.timeline.mock_calls == [
        call.public(news_id = 2, as_of = ANY),
        call.record(user_id = 42, news_id = 2, viewed_at = ANY),
        call.commit(),
    ]
    public_time = context.news_repository.get_public_news_by_id.await_args.kwargs["as_of"]
    write_time = context.repository.record_view.await_args.kwargs["viewed_at"]
    assert public_time is write_time
    assert write_time.tzinfo is None and before <= write_time <= after
    context.session.rollback.assert_not_called()

@pytest.mark.asyncio
async def test_hidden_or_missing_news_never_writes_history(history_service) -> None:
    """公开查询返回空时回滚并抛出业务错误，不能先记录浏览再判定。"""
    context = history_service
    context.news_repository.get_public_news_by_id.return_value = None
    with pytest.raises(NewsNotFoundError):
        await context.service.record_view(user_id = 42, news_id = 2)
    assert context.timeline.mock_calls == [call.public(news_id = 2, as_of = ANY), call.rollback()]
    context.repository.record_view.assert_not_called()
    context.session.commit.assert_not_called()

@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["public", "record", "commit"])
async def test_failure_at_any_step_rolls_propagates(history_service, step) -> None:
    """查询、写入和提交失败均不伪装为成功或 404"""
    context = history_service
    error = RuntimeError("模拟浏览记录业务故障")
    target = {
        "public": context.news_repository.get_public_news_by_id,
        "record": context.repository.record_view,
        "commit": context.session.commit,
    } [step]
    target.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await context.service.record_view(user_id = 42, news_id = 2)
    assert captured.value is error
    context.session.rollback.assert_awaited_once()
    assert context.timeline.mock_calls[-1] == call.rollback()
    if step == "public":
        context.repository.record_view.assert_not_called()
    if step != "commit":
        context.session.commit.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [1452, 1062])
async def test_integrity_failure_is_not_treated_as_duplicate_success(history_service, code) -> None:
    """历史 upsert 的完整性错误不能套用收藏的重复成功分支。"""
    context = history_service
    error = IntegrityError("测试语句", {}, Exception(code, "模拟完整性错误"))
    context.repository.record_view.side_effect = error
    with pytest.raises(IntegrityError) as captured:
        await context.service.record_view(user_id = 42, news_id = 2)
    assert captured.value is error
    context.session.rollback.assert_awaited_once()
    context.session.commit.assert_not_called()

@pytest.mark.asyncio
async def test_each_request_visibility_and_commits_again(history_service) -> None:
    """模拟重复调用仍重新检查并提交，不在 Service 内缓存浏览状态。"""
    context = history_service
    for _ in range(2):
        await context.service.record_view(user_id = 42, news_id = 2)
    assert context.news_repository.get_public_news_by_id.await_count == 2
    assert context.repository.record_view.await_count == 2
    assert context.session.commit.await_count == 2
    context.session.rollback.assert_not_called()