"""收藏写接口的真实鉴权与响应测试，不连接开发数据库。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_news_favorite_service
from app.api.news_favorite import router
from app.core.config import settings
from app.core.database import get_db
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import NewsNotFoundError
from app.core.security import create_access_token
from app.models.user import User
from app.schemas.news_favorite import NewsFavoriteState
from app.services.news_favorite import NewsFavoriteService


@pytest.fixture
def favorite_api(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """保留真实 JWT 验证与查用户，只替换数据库和写业务服务。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-favorite-signing-key-" * 3)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = User(
        id=42, username="favorite-test", nickname="测试读者",
        password_hash="test-only-placeholder", is_active=True, token_version=0,
    )
    service = AsyncMock(spec=NewsFavoriteService)
    service.add_favorite.return_value = True
    service.remove_favorite.return_value = False
    app = FastAPI(debug=False)
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_news_favorite_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as client:
        yield SimpleNamespace(app=app, client=client, session=session, service=service)


def auth_header() -> dict[str, str]:
    """生成仅限测试的有效令牌，不打印令牌。"""
    token = create_access_token("42", token_version=0)
    return {"Authorization": f"Bearer {token}"}


def test_state_schema_uses_public_camel_case() -> None:
    """写操作响应只暴露新闻与收藏状态。"""
    state = NewsFavoriteState(news_id=2, is_favorite=False)
    assert state.model_dump(mode="json", by_alias=True) == {"newsId": 2, "isFavorite": False}


def test_service_dependency_reuses_supplied_session() -> None:
    """收藏服务与两个 Repository 都复用依赖传入的请求会话。"""
    session = AsyncMock(spec=AsyncSession)
    service = get_news_favorite_service(session)
    assert service.session is session
    assert service.repository.session is session
    assert service.news_repository.session is session


@pytest.mark.parametrize(("method", "name", "state", "message"), [
    ("PUT", "add_favorite", True, "收藏成功"),
    ("DELETE", "remove_favorite", False, "取消收藏成功"),
])
def test_write_returns_state_and_uses_authenticated_user(favorite_api, method, name, state, message) -> None:
    """不信任查询串中的 userId，取消返回 False 也应是成功响应。"""
    response = favorite_api.client.request(
        method, "/api/news/favorites/2", params={"userId": 999}, headers=auth_header()
    )
    assert response.status_code == 200
    assert response.json() == {
        "code": 200, "message": message, "data": {"newsId": 2, "isFavorite": state}
    }
    getattr(favorite_api.service, name).assert_awaited_once_with(user_id=42, news_id=2)
    favorite_api.session.get.assert_awaited_once_with(User, 42)
    favorite_api.session.commit.assert_not_called()


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_repeated_requests_keep_same_state(favorite_api, method) -> None:
    """路由重复调用仍透传相同状态，真实数据库幂等由 Service 负责。"""
    headers = auth_header()
    first = favorite_api.client.request(method, "/api/news/favorites/2", headers=headers)
    second = favorite_api.client.request(method, "/api/news/favorites/2", headers=headers)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
@pytest.mark.parametrize("authorization", [None, "Basic test", "Bearer not-a-jwt"])
def test_missing_or_invalid_auth_cannot_write(favorite_api, method, authorization) -> None:
    """未认证请求不进入写业务，也不泄露令牌信息。"""
    headers = {} if authorization is None else {"Authorization": authorization}
    response = favorite_api.client.request(method, "/api/news/favorites/2", headers=headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    favorite_api.service.add_favorite.assert_not_called()
    favorite_api.service.remove_favorite.assert_not_called()
    favorite_api.session.get.assert_not_called()


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
@pytest.mark.parametrize("reason", ["expired", "stale", "inactive", "missing"])
def test_unavailable_identity_cannot_write(favorite_api, method, reason) -> None:
    """过期 JWT、旧版本、停用与不存在用户均不得进入业务服务。"""
    headers = auth_header()
    if reason == "expired":
        now = datetime.now(UTC)
        token = jwt.encode(
            {"sub": "42", "ver": 0, "iat": now - timedelta(hours=2),
             "exp": now - timedelta(hours=1)}, settings.jwt_secret_key, algorithm="HS256"
        )
        headers = {"Authorization": f"Bearer {token}"}
    elif reason == "stale":
        favorite_api.session.get.return_value.token_version = 1
    elif reason == "inactive":
        favorite_api.session.get.return_value.is_active = False
    else:
        favorite_api.session.get.return_value = None
    response = favorite_api.client.request(method, "/api/news/favorites/2", headers=headers)
    assert response.status_code == 401
    favorite_api.service.add_favorite.assert_not_called()
    favorite_api.service.remove_favorite.assert_not_called()


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
@pytest.mark.parametrize("news_id", ["0", "-1", "2147483648", "abc"])
def test_invalid_news_id_is_rejected(favorite_api, method, news_id) -> None:
    """已认证请求的非法新闻 ID 返回统一 422，不执行业务。"""
    response = favorite_api.client.request(
        method, f"/api/news/favorites/{news_id}", headers=auth_header()
    )
    assert response.status_code == 422
    assert response.json() == {"code": 422, "message": "请求参数不符合要求", "data": None}
    favorite_api.service.add_favorite.assert_not_called()
    favorite_api.service.remove_favorite.assert_not_called()


def test_add_hidden_news_maps_to_fixed_404(favorite_api) -> None:
    """不可访问新闻沿用统一 404，不回显内部异常文案。"""
    favorite_api.service.add_favorite.side_effect = NewsNotFoundError("隐藏内部标题")
    response = favorite_api.client.put("/api/news/favorites/2", headers=auth_header())
    assert response.status_code == 404
    assert response.json() == {"code": 404, "message": "新闻不存在或不可访问", "data": None}
    assert "隐藏内部标题" not in response.text


@pytest.mark.parametrize(("method", "name"), [("PUT", "add_favorite"), ("DELETE", "remove_favorite")])
def test_internal_failure_is_not_fake_success(favorite_api, method, name) -> None:
    """故障保留 500 语义，不伪装成未收藏状态或 404。"""
    getattr(favorite_api.service, name).side_effect = RuntimeError("内部故障详情")
    response = favorite_api.client.request(method, "/api/news/favorites/2", headers=auth_header())
    assert response.status_code == 500
    assert "内部故障详情" not in response.text


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_route_does_not_reread_orm_user_after_service(favorite_api, method) -> None:
    """模拟服务回滚使用户属性过期，响应不得再次读取用户。"""
    class OneReadUser:
        """只允许读取一次 ID，模拟失效后的异步 ORM 访问风险。"""
        reads = 0

        @property
        def id(self):
            self.reads += 1
            if self.reads > 1:
                raise RuntimeError("回滚后不应再次读取用户属性")
            return 42

    user = OneReadUser()
    favorite_api.app.dependency_overrides[get_current_user] = lambda: user
    response = favorite_api.client.request(method, "/api/news/favorites/2")
    assert response.status_code == 200
    assert user.reads == 1


def test_real_app_mounts_authenticated_write_routes() -> None:
    """真实应用挂载路由，OpenAPI 记录 Bearer 安全要求与路径参数。"""
    from app.main import app

    operations = app.openapi()["paths"]["/api/news/favorites/{news_id}"]
    for method in ("put", "delete"):
        operation = operations[method]
        assert operation.get("security")
        assert "requestBody" not in operation
        parameter = next(item for item in operation["parameters"] if item["name"] == "news_id")
        assert parameter["in"] == "path" and parameter["required"] is True
        assert parameter["schema"]["minimum"] == 1
        assert parameter["schema"]["maximum"] == 2_147_483_647
