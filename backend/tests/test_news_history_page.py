"""历史卡片 Schema 与分页业务测试，不连接开发数据库。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, Mock, call

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.news_history import NewsHistoryRepository
from app.schemas.news_history import NewsHistoryItem, NewsHistoryPage
from app.services.news_history import NewsHistoryService

PUBLISHED_AT = datetime(2026, 12, 1, 10)
VIEWED_AT = datetime(2026, 12, 6, 12)


def news_card(news_id: int) -> SimpleNamespace:
    """构造卡片字段与不应泄露的内部字段。"""
    return SimpleNamespace(
        id = news_id, title = f"历史新闻{news_id}", description = "测试摘要",
        image_url = "/test.png", author = None, category_id = 1, views = 7,
        publish_time = PUBLISHED_AT, content = "内部正文", status = "published",
        source_name = "内部来源", source_url = "内部地址", user_id = 999,
    )


def history_item(viewed_at: datetime) -> NewsHistoryItem:
    """构造公开历史卡片，便于单独验证时间规范化。"""
    return NewsHistoryItem(
        id = 2, title = "历史新闻", category_id = 1, views = 0,
        publish_time = PUBLISHED_AT, last_viewed_at = viewed_at,
    )


@pytest.mark.parametrize("viewed_at", [
    VIEWED_AT,
    VIEWED_AT.replace(tzinfo = UTC),
    datetime(2026, 12, 6, 20, tzinfo = timezone(timedelta(hours = 8))),
])
def test_history_time_serializes_as_utc(viewed_at) -> None:
    """无时区按约定视作 UTC，有时区输入按真实时刻转换。"""
    item = history_item(viewed_at)
    result = item.model_dump(mode = "json", by_alias = True)
    assert item.last_viewed_at == VIEWED_AT.replace(tzinfo = UTC)
    assert result["lastViewedAt"] == "2026-12-06T12:00:00Z"
    assert result["publishTime"] == "2026-12-01T10:00:00Z"


def test_page_uses_public_aliases() -> None:
    """分页输出 list、total、hasMore，卡片保留驼峰字段。"""
    page = NewsHistoryPage(items = [history_item(VIEWED_AT)], total = 2, has_more = True)
    result = page.model_dump(mode = "json", by_alias = True)
    assert set(result) == {"list", "total", "hasMore"}
    assert result["total"] == 2 and result["hasMore"] is True
    assert result["list"][0]["categoryId"] == 1
    assert result["list"][0]["lastViewedAt"] == "2026-12-06T12:00:00Z"


@pytest.mark.parametrize("invalid", [None, "not-a-date"])
def test_invalid_history_time_is_rejected(invalid) -> None:
    """历史时间不可为空或无效，不能替换为当前时间。"""
    with pytest.raises(ValidationError):
        history_item(invalid)


@pytest.fixture
def history_page_service() -> Iterator[SimpleNamespace]:
    """替换分页仓储并记录两次查询顺序，不执行真实 SQL。"""
    session = AsyncMock(spec = AsyncSession)
    service = NewsHistoryService(session)
    repository = AsyncMock(spec = NewsHistoryRepository)
    service.repository = repository
    timeline = Mock()
    timeline.attach_mock(repository.count_public_history, "count")
    timeline.attach_mock(repository.list_public_history, "list")
    yield SimpleNamespace(service = service, session = session, repository = repository, timeline = timeline)
    for name in ("add", "flush", "commit", "rollback", "close", "execute", "scalar", "scalars"):
        getattr(session, name).assert_not_called()
    repository.record_view.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("page", "page_size", "total", "news_ids", "has_more"), [
    (1, 2, 5, [9, 2], True),
    (2, 2, 4, [7, 1], False),
    (3, 2, 5, [3], False),
    (1, 10, 0, [], False),
    (9, 2, 4, [], False),
])
async def test_page_preserves_order_times_and_pagination(
    history_page_service, page, page_size, total, news_ids, has_more,
) -> None:
    """共用同一时间过滤、正确偏移，并用返回条数计算下一页标记。"""
    context = history_page_service
    rows = [(news_card(news_id), VIEWED_AT - timedelta(minutes = index)) for index, news_id in enumerate(news_ids)]
    context.repository.count_public_history.return_value = total
    context.repository.list_public_history.return_value = rows
    before = datetime.now(UTC).replace(tzinfo = None)
    result = await context.service.list_history(user_id = 42, page = page, page_size = page_size)
    after = datetime.now(UTC).replace(tzinfo = None)
    offset = (page - 1) * page_size
    assert context.timeline.mock_calls == [
        call.count(user_id = 42, as_of = ANY),
        call.list(user_id = 42, offset = offset, limit = page_size, as_of = ANY),
    ]
    count_time = context.repository.count_public_history.await_args.kwargs["as_of"]
    list_time = context.repository.list_public_history.await_args.kwargs["as_of"]
    assert count_time is list_time
    assert count_time.tzinfo is None and before <= count_time <= after
    assert isinstance(result, NewsHistoryPage)
    assert result.total == total and result.has_more is has_more
    assert [item.id for item in result.items] == news_ids
    for item, (news, viewed_at) in zip(result.items, rows, strict = True):
        assert item.last_viewed_at == viewed_at.replace(tzinfo = UTC)
        assert item.publish_time == PUBLISHED_AT.replace(tzinfo = UTC)
        assert item.image == news.image_url
        assert "last_viewed_at" not in vars(news)
        assert "content" not in item.model_dump()
        assert "user_id" not in item.model_dump()
        assert "status" not in item.model_dump()
    assert "hasMore" in result.model_dump(mode = "json", by_alias = True)


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["count", "list"])
async def test_query_error_is_not_empty_success(history_page_service, step) -> None:
    """计数或列表查询失败时原样抛出，不返回空页。"""
    context = history_page_service
    context.repository.count_public_history.return_value = 1
    error = RuntimeError("模拟历史分页业务故障")
    target = context.repository.count_public_history if step == "count" else context.repository.list_public_history
    target.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await context.service.list_history(user_id = 42, page = 1, page_size = 10)
    assert captured.value is error
    if step == "count":
        context.repository.list_public_history.assert_not_called()


@pytest.mark.asyncio
async def test_invalid_repository_data_is_not_silently_skipped(history_page_service) -> None:
    """仓储时间缺失时暴露响应校验故障，不伪造时间或跳过坏行。"""
    context = history_page_service
    context.repository.count_public_history.return_value = 1
    context.repository.list_public_history.return_value = [(news_card(2), None)]
    with pytest.raises(ValidationError):
        await context.service.list_history(user_id = 42, page = 1, page_size = 10)