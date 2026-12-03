"""收藏状态的只读业务与鉴权接口测试，不连接开发数据库。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, Mock, call

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_news_favorite_service
from app.api.news_favorite import router
from app.core.config import settings
from app.core.database import get_db
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import NewsNotFoundError
from app.core.security import create_access_token
from app.models.user import User
from app.repositories.news import NewsRepository
from app.repositories.news_favorite import NewsFavoriteRepository
from app.services.news_favorite import NewsFavoriteService


@pytest.fixture
def state_service() -> Iterator[SimpleNamespace]:
    """提供模拟会话与仓储，禁止状态查询执行任何写操作。"""
    session = AsyncMock(spec=AsyncSession)
    service = NewsFavoriteService(session)
    repository = AsyncMock(spec=NewsFavoriteRepository)
    news_repository = AsyncMock(spec=NewsRepository)
    service.repository = repository
    service.news_repository = news_repository
    news_repository.get_public_news_by_id.return_value = SimpleNamespace(id=2)
    timeline = Mock()
    timeline.attach_mock(news_repository.get_public_news_by_id, "public")
    timeline.attach_mock(repository.get_by_user_and_news, "get")
    yield SimpleNamespace(
        service=service, session=session, repository=repository,
        news_repository=news_repository, timeline=timeline,
    )
    repository.create.assert_not_called()
    repository.delete_by_user_and_news.assert_not_called()
    for name in ("add", "flush", "commit", "rollback", "close"):
        getattr(session, name).assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("exists", [True, False])
async def test_state_checks_visibility_before_current_user_relation(state_service, exists) -> None:
    """先按 UTC 时间检查公开性，再查询当前用户，返回严格布尔值。"""
    context = state_service
    context.repository.get_by_user_and_news.return_value = (
        SimpleNamespace(user_id=42, news_id=2) if exists else None
    )
    before = datetime.now(UTC).replace(tzinfo=None)
    result = await context.service.get_favorite_state(user_id=42, news_id=2)
    after = datetime.now(UTC).replace(tzinfo=None)
    assert result is exists
    assert context.timeline.mock_calls == [
        call.public(news_id=2, as_of=ANY), call.get(user_id=42, news_id=2),
    ]
    as_of = context.news_repository.get_public_news_by_id.await_args.kwargs["as_of"]
    assert as_of.tzinfo is None and before <= as_of <= after


@pytest.mark.asyncio
async def test_hidden_news_is_not_returned_as_unfavorited(state_service) -> None:
    """即使存在历史收藏，不可见新闻也报 404 业务异常。"""
    state_service.news_repository.get_public_news_by_id.return_value = None
    state_service.repository.get_by_user_and_news.return_value = SimpleNamespace(id=8)
    with pytest.raises(NewsNotFoundError):
        await state_service.service.get_favorite_state(user_id=42, news_id=2)
    state_service.repository.get_by_user_and_news.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("step", ["public", "relation"])
async def test_state_database_error_propagates(state_service, step) -> None:
    """数据库故障不伪装为未收藏；异常交给请求会话生命周期处理。"""
    target = (
        state_service.news_repository.get_public_news_by_id if step == "public"
        else state_service.repository.get_by_user_and_news
    )
    error = RuntimeError("模拟只读查询故障")
    target.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await state_service.service.get_favorite_state(user_id=42, news_id=2)
    assert captured.value is error
    if step == "public":
        state_service.repository.get_by_user_and_news.assert_not_called()


@pytest.fixture
def state_api(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """保留真实 JWT 与用户校验，替换数据库及收藏业务服务。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-state-signing-key-" * 3)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = User(
        id=42, username="state-test", nickname="测试读者",
        password_hash="test-only-placeholder", is_active=True, token_version=0,
    )
    service = AsyncMock(spec=NewsFavoriteService)
    service.get_favorite_state.return_value = False
    app = FastAPI(debug=False)
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_news_favorite_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as client:
        yield SimpleNamespace(app=app, client=client, session=session, service=service)
    service.add_favorite.assert_not_called()
    service.remove_favorite.assert_not_called()
    session.commit.assert_not_called()


def state_auth_header(user_id: int = 42) -> dict[str, str]:
    """创建只用于本文件测试的签名令牌，不打印令牌。"""
    token = create_access_token(str(user_id), token_version=0)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("is_favorite", [True, False])
def test_get_state_uses_authenticated_user(state_api, is_favorite) -> None:
    """忽略客户端 userId，未收藏同样返回 200。"""
    state_api.service.get_favorite_state.return_value = is_favorite
    response = state_api.client.get(
        "/api/news/favorites/2", params={"userId": 999}, headers=state_auth_header()
    )
    assert response.status_code == 200
    assert response.json() == {
        "code": 200, "message": "查询成功",
        "data": {"newsId": 2, "isFavorite": is_favorite},
    }
    state_api.session.get.assert_awaited_once_with(User, 42)
    state_api.service.get_favorite_state.assert_awaited_once_with(user_id=42, news_id=2)


def test_two_identities_are_forwarded_separately(state_api) -> None:
    """同一新闻的两次认证请求分别使用各自用户主键。"""
    for user_id in (42, 43):
        state_api.session.get.return_value.id = user_id
        response = state_api.client.get(
            "/api/news/favorites/2", headers=state_auth_header(user_id)
        )
        assert response.status_code == 200
    assert state_api.service.get_favorite_state.await_args_list == [
        call(user_id=42, news_id=2), call(user_id=43, news_id=2),
    ]
    assert state_api.session.get.await_args_list == [call(User, 42), call(User, 43)]


@pytest.mark.parametrize("authorization", [None, "Basic test", "Bearer not-a-jwt"])
def test_get_state_requires_valid_auth(state_api, authorization) -> None:
    """缺失或无效认证不能进入收藏查询。"""
    headers = {} if authorization is None else {"Authorization": authorization}
    response = state_api.client.get("/api/news/favorites/2", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    state_api.service.get_favorite_state.assert_not_called()
    state_api.session.get.assert_not_called()


@pytest.mark.parametrize("reason", ["expired", "stale", "inactive", "missing"])
def test_get_state_rejects_unavailable_identity(state_api, reason) -> None:
    """过期、旧版本、停用和不存在用户均返回 401。"""
    headers = state_auth_header()
    if reason == "expired":
        now = datetime.now(UTC)
        token = jwt.encode(
            {"sub": "42", "ver": 0, "iat": now - timedelta(hours=2),
             "exp": now - timedelta(hours=1)}, settings.jwt_secret_key, algorithm="HS256"
        )
        headers = {"Authorization": f"Bearer {token}"}
    elif reason == "stale":
        state_api.session.get.return_value.token_version = 1
    elif reason == "inactive":
        state_api.session.get.return_value.is_active = False
    else:
        state_api.session.get.return_value = None
    response = state_api.client.get("/api/news/favorites/2", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    state_api.service.get_favorite_state.assert_not_called()


@pytest.mark.parametrize("news_id", ["0", "-1", "2147483648", "abc"])
def test_get_state_validates_news_id(state_api, news_id) -> None:
    """已认证请求的无效新闻主键返回统一 422。"""
    response = state_api.client.get(
        f"/api/news/favorites/{news_id}", headers=state_auth_header()
    )
    assert response.status_code == 422
    assert response.json() == {"code": 422, "message": "请求参数不符合要求", "data": None}
    state_api.service.get_favorite_state.assert_not_called()


def test_get_hidden_news_returns_fixed_404(state_api) -> None:
    """不可见新闻不泄露历史收藏或内部标题。"""
    state_api.service.get_favorite_state.side_effect = NewsNotFoundError("内部标题")
    response = state_api.client.get("/api/news/favorites/2", headers=state_auth_header())
    assert response.status_code == 404
    assert response.json() == {"code": 404, "message": "新闻不存在或不可访问", "data": None}
    assert "内部标题" not in response.text


def test_get_state_failure_is_500_not_false(state_api) -> None:
    """查询失败不得返回 200 和 False，也不回显内部故障。"""
    state_api.service.get_favorite_state.side_effect = RuntimeError("内部故障详情")
    response = state_api.client.get("/api/news/favorites/2", headers=state_auth_header())
    assert response.status_code == 500
    assert "内部故障详情" not in response.text


def test_real_app_mounts_state_and_existing_write_routes() -> None:
    """真实应用保留写接口，并声明 GET 的鉴权和参数范围。"""
    from app.main import app

    operations = app.openapi()["paths"]["/api/news/favorites/{news_id}"]
    assert {"get", "put", "delete"} <= operations.keys()
    operation = operations["get"]
    assert operation.get("security")
    assert "requestBody" not in operation
    parameter = next(item for item in operation["parameters"] if item["name"] == "news_id")
    assert parameter["in"] == "path" and parameter["required"] is True
    assert parameter["schema"]["minimum"] == 1
    assert parameter["schema"]["maximum"] == 2_147_483_647
