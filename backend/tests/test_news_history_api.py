"""浏览记录接口鉴权、参数与响应测试，不连接开发数据库。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_news_history_service
from app.api.news_history import router
from app.core.config import settings
from app.core.database import get_db
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import NewsNotFoundError
from app.core.security import create_access_token
from app.models.user import User
from app.services.news_history import NewsHistoryService


@pytest.fixture
def history_api(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """保留真实 JWT 校验，只替换数据库会话与写业务服务。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-history-signing-key-" * 3)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    session = AsyncMock(spec = AsyncSession)
    session.get.return_value = User(
        id = 42, username = "history-test", nickname = "测试读者",
        password_hash = "test-only-placeholder", is_active = True, token_version = 0,
    )
    service = AsyncMock(spec = NewsHistoryService)
    service.record_view.return_value = None
    app = FastAPI(debug = False)
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_news_history_service] = lambda: service
    with TestClient(app, raise_server_exceptions = False) as client:
        yield SimpleNamespace(app = app, client = client, session = session, service = service)


def auth_header() -> dict[str, str]:
    """生成测试专用令牌，不打印令牌。"""
    token = create_access_token("42", token_version = 0)
    return {"Authorization": f"Bearer {token}"}


def test_history_dependency_shares_request_session() -> None:
    """业务与两个仓储使用依赖传入的同一个会话。"""
    session = AsyncMock(spec = AsyncSession)
    service = get_news_history_service(session)
    assert service.session is session
    assert service.repository.session is session
    assert service.news_repository.session is session


def test_record_uses_identity_and_returns_success_on_none(history_api) -> None:
    """忽略客户端伪造身份和时间，None 返回值也表示调用成功。"""
    response = history_api.client.post(
        "/api/news/history/2", headers = auth_header(),
        params = {"userId": 999, "viewedAt": "2099-01-01T00:00:00Z"},
        json = {"userId": 999, "newsId": 888, "viewedAt": "2099-01-01T00:00:00Z"},
    )
    assert response.status_code == 200
    assert response.json() == {"code": 200, "message": "记录浏览成功", "data": None}
    history_api.service.record_view.assert_awaited_once_with(user_id = 42, news_id = 2)
    history_api.session.get.assert_awaited_once_with(User, 42)
    history_api.session.commit.assert_not_called()
    history_api.session.rollback.assert_not_called()


@pytest.mark.parametrize("authorization", [None, "Basic test", "Bearer not-a-jwt"])
def test_missing_or_invalid_auth_never_records(history_api, authorization) -> None:
    """未认证请求返回固定 401，不进入写业务。"""
    headers = {} if authorization is None else {"Authorization": authorization}
    response = history_api.client.post("/api/news/history/2", headers = headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    history_api.service.record_view.assert_not_called()
    history_api.session.get.assert_not_called()


@pytest.mark.parametrize("reason", ["expired", "stale", "inactive", "missing"])
def test_unavailable_identity_never_records(history_api, reason) -> None:
    """过期令牌、版本失效、停用和不存在用户都不能写入。"""
    headers = auth_header()
    if reason == "expired":
        now = datetime.now(UTC)
        token = jwt.encode(
            {"sub": "42", "ver": 0, "iat": now - timedelta(hours = 2),
             "exp": now - timedelta(hours = 1)},
            settings.jwt_secret_key, algorithm = "HS256",
        )
        headers = {"Authorization": f"Bearer {token}"}
    elif reason == "stale":
        history_api.session.get.return_value.token_version = 1
    elif reason == "inactive":
        history_api.session.get.return_value.is_active = False
    else:
        history_api.session.get.return_value = None
    response = history_api.client.post("/api/news/history/2", headers = headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    history_api.service.record_view.assert_not_called()


@pytest.mark.parametrize("news_id", ["0", "-1", "2147483648", "abc"])
def test_invalid_news_id_never_records(history_api, news_id) -> None:
    """已认证请求的非法新闻 ID 返回统一 422。"""
    response = history_api.client.post(f"/api/news/history/{news_id}", headers = auth_header())
    assert response.status_code == 422
    assert response.json() == {"code": 422, "message": "请求参数不符合要求", "data": None}
    history_api.service.record_view.assert_not_called()


def test_invisible_news_maps_to_fixed_404(history_api) -> None:
    """不可访问新闻不回显内部异常说明。"""
    history_api.service.record_view.side_effect = NewsNotFoundError("内部新闻标题")
    response = history_api.client.post("/api/news/history/2", headers = auth_header())
    assert response.status_code == 404
    assert response.json() == {"code": 404, "message": "新闻不存在或不可访问", "data": None}
    assert "内部新闻标题" not in response.text


def test_internal_error_is_not_fake_success(history_api) -> None:
    """内部错误保留 500，不伪装成功、401 或 404。"""
    history_api.service.record_view.side_effect = RuntimeError("内部浏览记录故障")
    response = history_api.client.post("/api/news/history/2", headers = auth_header())
    assert response.status_code == 500
    assert "内部浏览记录故障" not in response.text


def test_each_post_calls_service_again(history_api) -> None:
    """每次 POST 都进入业务层；这里不声称验证真实数据库去重。"""
    headers = auth_header()
    for _ in range(2):
        response = history_api.client.post("/api/news/history/2", headers = headers)
        assert response.status_code == 200
    assert history_api.service.record_view.await_count == 2


def test_route_reads_user_id_once(history_api) -> None:
    """模拟用户属性失效风险，业务调用后不能再次读取 ORM 用户。"""
    class OneReadUser:
        """只允许路由复制一次 ID。"""

        reads = 0

        @property
        def id(self):
            """第二次读取时模拟 ORM 过期错误。"""
            self.reads += 1
            if self.reads > 1:
                raise RuntimeError("业务调用后不能再读用户 ID")
            return 42

    user = OneReadUser()
    history_api.app.dependency_overrides[get_current_user] = lambda: user
    response = history_api.client.post("/api/news/history/2")
    assert response.status_code == 200
    assert user.reads == 1
    history_api.service.record_view.assert_awaited_once_with(user_id = 42, news_id = 2)


def test_real_app_mounts_authenticated_post_without_body() -> None:
    """主应用挂载接口，OpenAPI 声明鉴权和 ID 范围，不要求请求体。"""
    from app.main import app

    operation = app.openapi()["paths"]["/api/news/history/{news_id}"]["post"]
    assert operation.get("security")
    assert "requestBody" not in operation
    parameter = next(item for item in operation["parameters"] if item["name"] == "news_id")
    assert parameter["in"] == "path" and parameter["required"] is True
    assert parameter["schema"]["minimum"] == 1
    assert parameter["schema"]["maximum"] == 2_147_483_647