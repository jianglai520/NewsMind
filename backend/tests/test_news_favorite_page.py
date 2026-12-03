"""收藏分页 Service 与鉴权 API 测试，不连接开发数据库。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, Mock, call

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_news_favorite_service
from app.api.news_favorite import router
from app.core.config import settings
from app.core.database import get_db
from app.core.exception_handlers import register_exception_handlers
from app.core.security import create_access_token
from app.models import News, User
from app.repositories.news_favorite import NewsFavoriteRepository
from app.schemas.news import NewsListItem, NewsListPage
from app.services.news_favorite import NewsFavoriteService


def make_card_news(news_id: int) -> News:
    """构造只用于卡片转换的新闻，不执行数据库插入。"""
    return News(
        id=news_id, title=f"收藏新闻{news_id}", description="测试摘要",
        content="不应输出的正文", image_url="https://example.com/card.jpg",
        author="测试作者", category_id=3, views=7, status="published",
        publish_time=datetime(2026, 12, 1, 12),
    )


@pytest.fixture
def page_service() -> Iterator[SimpleNamespace]:
    """替换仓储，确认只读 Service 不执行写操作或额外新闻查询。"""
    session = AsyncMock(spec=AsyncSession)
    service = NewsFavoriteService(session)
    repository = AsyncMock(spec=NewsFavoriteRepository)
    service.repository = repository
    service.news_repository = AsyncMock()
    timeline = Mock()
    timeline.attach_mock(repository.count_public_favorites, "count")
    timeline.attach_mock(repository.list_public_favorites, "list")
    yield SimpleNamespace(service=service, repository=repository, timeline=timeline)
    repository.create.assert_not_called()
    repository.delete_by_user_and_news.assert_not_called()
    repository.get_by_user_and_news.assert_not_called()
    service.news_repository.get_public_news_by_id.assert_not_called()
    for name in ("add", "flush", "commit", "rollback", "close"):
        getattr(session, name).assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("page", "page_size", "ids", "total", "has_more"), [
    (1, 2, [2, 7], 5, True),
    (2, 2, [1, 9], 4, False),
    (3, 2, [], 4, False),
    (1, 10, [], 0, False),
    (1, 1, [8], 2, True),
])
async def test_service_reuses_user_time_and_preserves_repository_order(
    page_service, page, page_size, ids, total, has_more
) -> None:
    """计数和列表共用身份及时间，保留仓储顺序并计算分页字段。"""
    context = page_service
    context.repository.count_public_favorites.return_value = total
    context.repository.list_public_favorites.return_value = [make_card_news(value) for value in ids]
    before = datetime.now(UTC).replace(tzinfo=None)
    result = await context.service.list_favorites(user_id=42, page=page, page_size=page_size)
    after = datetime.now(UTC).replace(tzinfo=None)
    offset = (page - 1) * page_size
    assert context.timeline.mock_calls == [
        call.count(user_id=42, as_of=ANY),
        call.list(user_id=42, offset=offset, limit=page_size, as_of=ANY),
    ]
    count_time = context.repository.count_public_favorites.await_args.kwargs["as_of"]
    list_time = context.repository.list_public_favorites.await_args.kwargs["as_of"]
    assert count_time is list_time
    assert count_time.tzinfo is None and before <= count_time <= after
    assert isinstance(result, NewsListPage)
    assert [item.id for item in result.items] == ids
    assert (result.total, result.has_more) == (total, has_more)
    body = result.model_dump(mode="json", by_alias=True)
    assert set(body) == {"list", "total", "hasMore"}
    for card in body["list"]:
        assert set(card) == {
            "id", "title", "description", "image", "author", "categoryId", "views", "publishTime"
        }
        assert card["publishTime"].endswith("Z")
        assert card["image"] == "https://example.com/card.jpg"


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["count", "list"])
async def test_service_does_not_hide_query_failure(page_service, step) -> None:
    """查询错误上抛，不返回伪造空列表。"""
    context = page_service
    context.repository.count_public_favorites.return_value = 1
    error = RuntimeError("模拟收藏分页故障")
    target = (
        context.repository.count_public_favorites if step == "count"
        else context.repository.list_public_favorites
    )
    target.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await context.service.list_favorites(user_id=42, page=1, page_size=10)
    assert captured.value is error
    if step == "count":
        context.repository.list_public_favorites.assert_not_called()


@pytest.mark.asyncio
async def test_service_does_not_skip_invalid_card(page_service) -> None:
    """数据转换失败不静默丢弃记录，避免错误分页。"""
    page_service.repository.count_public_favorites.return_value = 1
    page_service.repository.list_public_favorites.return_value = [SimpleNamespace(id=2)]
    with pytest.raises(ValidationError):
        await page_service.service.list_favorites(user_id=42, page=1, page_size=10)


@pytest.fixture
def page_api(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """保留真实 JWT 与用户检查，模拟数据库和收藏业务服务。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-page-signing-key-" * 3)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = User(
        id=42, username="page-test", nickname="分页测试读者",
        password_hash="test-only-placeholder", is_active=True, token_version=0,
    )
    service = AsyncMock(spec=NewsFavoriteService)
    service.list_favorites.return_value = NewsListPage(
        items=[NewsListItem.model_validate(make_card_news(2))], total=1, has_more=False
    )
    app = FastAPI(debug=False)
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_news_favorite_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as client:
        yield SimpleNamespace(app=app, client=client, session=session, service=service)
    service.get_favorite_state.assert_not_called()
    service.add_favorite.assert_not_called()
    service.remove_favorite.assert_not_called()
    session.commit.assert_not_called()


def page_auth_header(user_id: int = 42) -> dict[str, str]:
    """生成仅限测试的认证头，不打印令牌。"""
    token = create_access_token(str(user_id), token_version=0)
    return {"Authorization": f"Bearer {token}"}


def test_static_list_route_uses_defaults_and_public_card(page_api) -> None:
    """实际请求 /list，防止动态路由抢先匹配导致 422。"""
    response = page_api.client.get("/api/news/favorites/list", headers=page_auth_header())
    assert response.status_code == 200
    assert response.json() == {
        "code": 200, "message": "获取收藏列表成功", "data": {
            "list": [{
                "id": 2, "title": "收藏新闻2", "description": "测试摘要",
                "image": "https://example.com/card.jpg", "author": "测试作者",
                "categoryId": 3, "views": 7, "publishTime": "2026-12-01T12:00:00Z",
            }], "total": 1, "hasMore": False,
        },
    }
    page_api.service.list_favorites.assert_awaited_once_with(user_id=42, page=1, page_size=10)
    page_api.session.get.assert_awaited_once_with(User, 42)


@pytest.mark.parametrize(("page", "page_size"), [(2, 3), (1, 1), (10000, 100)])
def test_page_alias_bounds_and_authenticated_identity(page_api, page, page_size) -> None:
    """使用 pageSize 别名并忽略客户端 userId，接受合法边界。"""
    response = page_api.client.get(
        "/api/news/favorites/list", headers=page_auth_header(),
        params={"page": page, "pageSize": page_size, "userId": 999},
    )
    assert response.status_code == 200
    page_api.service.list_favorites.assert_awaited_once_with(
        user_id=42, page=page, page_size=page_size
    )


@pytest.mark.parametrize(("key", "value"), [
    ("page", "0"), ("page", "-1"), ("page", "10001"), ("page", "abc"),
    ("pageSize", "0"), ("pageSize", "-1"), ("pageSize", "101"), ("pageSize", "abc"),
])
def test_invalid_pagination_is_fixed_422(page_api, key, value) -> None:
    """已认证请求的非法分页返回统一 422，不进入业务。"""
    response = page_api.client.get(
        "/api/news/favorites/list", headers=page_auth_header(), params={key: value}
    )
    assert response.status_code == 422
    assert response.json() == {"code": 422, "message": "请求参数不符合要求", "data": None}
    page_api.service.list_favorites.assert_not_called()


@pytest.mark.parametrize("authorization", [None, "Basic test", "Bearer not-a-jwt"])
def test_list_requires_authentication(page_api, authorization) -> None:
    """无效身份不能读取收藏列表。"""
    headers = {} if authorization is None else {"Authorization": authorization}
    response = page_api.client.get("/api/news/favorites/list", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    page_api.service.list_favorites.assert_not_called()
    page_api.session.get.assert_not_called()


@pytest.mark.parametrize("reason", ["expired", "stale", "inactive", "missing"])
def test_list_rejects_unavailable_identity(page_api, reason) -> None:
    """过期、旧版本、停用与不存在用户均不能查询收藏。"""
    headers = page_auth_header()
    if reason == "expired":
        now = datetime.now(UTC)
        token = jwt.encode(
            {"sub": "42", "ver": 0, "iat": now - timedelta(hours=2),
             "exp": now - timedelta(hours=1)}, settings.jwt_secret_key, algorithm="HS256"
        )
        headers = {"Authorization": f"Bearer {token}"}
    elif reason == "stale":
        page_api.session.get.return_value.token_version = 1
    elif reason == "inactive":
        page_api.session.get.return_value.is_active = False
    else:
        page_api.session.get.return_value = None
    response = page_api.client.get("/api/news/favorites/list", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    page_api.service.list_favorites.assert_not_called()


@pytest.mark.parametrize("total", [0, 4])
def test_empty_or_out_of_range_page_is_success(page_api, total) -> None:
    """没有收藏或页码越界都返回 200 空列表，保留正确总数。"""
    page_api.service.list_favorites.return_value = NewsListPage(items=[], total=total, has_more=False)
    response = page_api.client.get(
        "/api/news/favorites/list", headers=page_auth_header(), params={"page": 5}
    )
    assert response.status_code == 200
    assert response.json()["data"] == {"list": [], "total": total, "hasMore": False}


def test_two_users_are_forwarded_independently(page_api) -> None:
    """两次模拟认证分别向 Service 传递对应用户主键。"""
    for user_id in (42, 43):
        page_api.session.get.return_value.id = user_id
        response = page_api.client.get(
            "/api/news/favorites/list", headers=page_auth_header(user_id)
        )
        assert response.status_code == 200
    assert page_api.service.list_favorites.await_args_list == [
        call(user_id=42, page=1, page_size=10), call(user_id=43, page=1, page_size=10),
    ]
    assert page_api.session.get.await_args_list == [call(User, 42), call(User, 43)]


def test_list_failure_is_500_not_empty_success(page_api) -> None:
    """业务失败不能伪装为空页，也不能回显内部故障。"""
    page_api.service.list_favorites.side_effect = RuntimeError("内部故障详情")
    response = page_api.client.get("/api/news/favorites/list", headers=page_auth_header())
    assert response.status_code == 500
    assert "内部故障详情" not in response.text


def test_real_app_mounts_list_and_preserves_state_routes() -> None:
    """真实应用声明静态分页路径、鉴权和分页边界，保留原接口。"""
    from app.main import app

    paths = app.openapi()["paths"]
    operation = paths["/api/news/favorites/list"]["get"]
    assert operation.get("security")
    assert "requestBody" not in operation
    parameters = {item["name"]: item for item in operation["parameters"]}
    assert set(parameters) == {"page", "pageSize"}
    for key, default, maximum in (("page", 1, 10000), ("pageSize", 10, 100)):
        assert parameters[key]["in"] == "query"
        assert parameters[key]["required"] is False
        schema = parameters[key]["schema"]
        assert (schema["minimum"], schema["maximum"], schema["default"]) == (1, maximum, default)
    assert {"get", "put", "delete"} <= paths["/api/news/favorites/{news_id}"].keys()
