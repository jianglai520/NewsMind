"""浏览历史列表的鉴权、分页与响应测试，不连接开发数据库。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, call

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
from app.core.security import create_access_token
from app.models.user import User
from app.schemas.news_history import NewsHistoryItem, NewsHistoryPage
from app.services.news_history import NewsHistoryService


def make_user(user_id: int) -> User:
    """构造有效的模拟用户，不写数据库。"""
    return User(
        id = user_id, username = f"history-page-{user_id}", nickname = "测试读者",
        password_hash = "test-only-placeholder", is_active = True, token_version = 0,
    )


def make_page(news_id: int = 2) -> NewsHistoryPage:
    """构造用于响应校验的历史卡片。"""
    return NewsHistoryPage(
        items = [NewsHistoryItem(
            id = news_id, title = f"历史新闻{news_id}", description = "测试摘要",
            image = "/test.png", author = None, category_id = 1, views = 7,
            publish_time = datetime(2026, 12, 1, 10),
            last_viewed_at = datetime(2026, 12, 6, 12),
        )],
        total = 1, has_more = False,
    )


def auth_header(user_id: int = 42) -> dict[str, str]:
    """生成测试专用认证头，不打印令牌。"""
    token = create_access_token(str(user_id), token_version = 0)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def history_page_api(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """保留真实 JWT 验证，仅替换数据库与历史业务服务。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-history-page-signing-key-" * 3)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    session = AsyncMock(spec = AsyncSession)
    session.get.return_value = make_user(42)
    service = AsyncMock(spec = NewsHistoryService)
    service.list_history.return_value = make_page()
    app = FastAPI(debug = False)
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_news_history_service] = lambda: service
    with TestClient(app, raise_server_exceptions = False) as client:
        yield SimpleNamespace(app = app, client = client, session = session, service = service)
    service.record_view.assert_not_called()
    for name in ("add", "flush", "commit", "rollback", "close", "execute", "scalar", "scalars"):
        getattr(session, name).assert_not_called()


def test_list_defaults_and_public_response(history_page_api) -> None:
    """实际访问静态列表路径，确认历史时间经过响应模型后仍保留。"""
    context = history_page_api
    response = context.client.get("/api/news/history/list", headers = auth_header())
    assert response.status_code == 200
    assert response.json() == {
        "code": 200, "message": "获取浏览历史成功", "data": {
            "list": [{
                "id": 2, "title": "历史新闻2", "description": "测试摘要",
                "image": "/test.png", "author": None, "categoryId": 1, "views": 7,
                "publishTime": "2026-12-01T10:00:00Z",
                "lastViewedAt": "2026-12-06T12:00:00Z",
            }], "total": 1, "hasMore": False,
        },
    }
    context.service.list_history.assert_awaited_once_with(user_id = 42, page = 1, page_size = 10)
    context.session.get.assert_awaited_once_with(User, 42)


@pytest.mark.parametrize(("page", "page_size"), [(2, 3), (1, 1), (10000, 100)])
def test_page_alias_bounds_and_current_user(history_page_api, page, page_size) -> None:
    """接受合法分页边界，身份不受客户端 userId 影响。"""
    response = history_page_api.client.get(
        "/api/news/history/list", headers = auth_header(),
        params = {"page": page, "pageSize": page_size, "userId": 999},
    )
    assert response.status_code == 200
    history_page_api.service.list_history.assert_awaited_once_with(
        user_id = 42, page = page, page_size = page_size,
    )


@pytest.mark.parametrize(("key", "value"), [
    ("page", "0"), ("page", "-1"), ("page", "10001"), ("page", "abc"),
    ("pageSize", "0"), ("pageSize", "-1"), ("pageSize", "101"), ("pageSize", "abc"),
])
def test_invalid_pagination_returns_fixed_422(history_page_api, key, value) -> None:
    """已认证请求的非法分页参数不进入业务层。"""
    response = history_page_api.client.get(
        "/api/news/history/list", headers = auth_header(), params = {key: value},
    )
    assert response.status_code == 422
    assert response.json() == {"code": 422, "message": "请求参数不符合要求", "data": None}
    history_page_api.service.list_history.assert_not_called()


@pytest.mark.parametrize("authorization", [None, "Basic test", "Bearer not-a-jwt"])
def test_missing_or_invalid_auth_cannot_list(history_page_api, authorization) -> None:
    """未认证时返回固定 401，不读列表或查询用户。"""
    headers = {} if authorization is None else {"Authorization": authorization}
    response = history_page_api.client.get("/api/news/history/list", headers = headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    history_page_api.service.list_history.assert_not_called()
    history_page_api.session.get.assert_not_called()


@pytest.mark.parametrize("reason", ["expired", "stale", "inactive", "missing"])
def test_unavailable_identity_cannot_list(history_page_api, reason) -> None:
    """令牌过期、版本失效、停用或不存在用户均不能读取历史。"""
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
        history_page_api.session.get.return_value.token_version = 1
    elif reason == "inactive":
        history_page_api.session.get.return_value.is_active = False
    else:
        history_page_api.session.get.return_value = None
    response = history_page_api.client.get("/api/news/history/list", headers = headers)
    assert response.status_code == 401
    assert response.json() == {"code": 401, "message": "请登录或重新登录", "data": None}
    history_page_api.service.list_history.assert_not_called()


@pytest.mark.parametrize("total", [0, 4])
def test_empty_or_out_of_range_page_is_success(history_page_api, total) -> None:
    """没有历史或页码越界均返回成功空页，不转换为 404。"""
    history_page_api.service.list_history.return_value = NewsHistoryPage(
        items = [], total = total, has_more = False,
    )
    response = history_page_api.client.get(
        "/api/news/history/list", headers = auth_header(), params = {"page": 5},
    )
    assert response.status_code == 200
    assert response.json()["data"] == {"list": [], "total": total, "hasMore": False}


def test_internal_failure_is_not_empty_success(history_page_api) -> None:
    """内部错误保持 500，不伪装空页或回显故障详情。"""
    history_page_api.service.list_history.side_effect = RuntimeError("内部历史查询故障")
    response = history_page_api.client.get("/api/news/history/list", headers = auth_header())
    assert response.status_code == 500
    assert "内部历史查询故障" not in response.text


def test_route_copies_user_id_once(history_page_api) -> None:
    """路由在调用业务前复制身份，响应不重复读取 ORM 用户。"""
    class OneReadUser:
        """模拟业务调用后不能再次读取的用户属性。"""

        reads = 0

        @property
        def id(self):
            """只允许一次 ID 读取。"""
            self.reads += 1
            if self.reads > 1:
                raise RuntimeError("不能重复读取用户 ID")
            return 42

    user = OneReadUser()
    history_page_api.app.dependency_overrides[get_current_user] = lambda: user
    response = history_page_api.client.get("/api/news/history/list")
    assert response.status_code == 200
    assert user.reads == 1


def test_two_identities_are_forwarded_separately(history_page_api) -> None:
    """模拟两位读者，验证各自身份透传，不声称真实数据库隔离已测。"""
    context = history_page_api
    context.session.get.side_effect = lambda model, user_id: make_user(user_id)
    context.service.list_history.side_effect = lambda **kwargs: make_page(kwargs["user_id"])
    for user_id in (42, 43):
        response = context.client.get(
            "/api/news/history/list", headers = auth_header(user_id), params = {"userId": 999},
        )
        assert response.status_code == 200
        assert response.json()["data"]["list"][0]["id"] == user_id
    assert context.service.list_history.await_args_list == [
        call(user_id = 42, page = 1, page_size = 10),
        call(user_id = 43, page = 1, page_size = 10),
    ]


def test_repeated_get_remains_read_only(history_page_api) -> None:
    """重复查询仍只调用读业务，不触发记录浏览。"""
    headers = auth_header()
    first = history_page_api.client.get("/api/news/history/list", headers = headers)
    second = history_page_api.client.get("/api/news/history/list", headers = headers)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert history_page_api.service.list_history.await_count == 2
    history_page_api.service.record_view.assert_not_called()


def test_main_app_mounts_authenticated_get_with_pagination() -> None:
    """真实主应用声明 GET 列表、Bearer 与分页边界，不要求请求体。"""
    from app.main import app

    operation = app.openapi()["paths"]["/api/news/history/list"]["get"]
    assert operation.get("security")
    assert "requestBody" not in operation
    params = {parameter["name"]: parameter for parameter in operation["parameters"]}
    assert set(params) == {"page", "pageSize"}
    assert params["page"]["schema"]["default"] == 1
    assert params["page"]["schema"]["minimum"] == 1
    assert params["page"]["schema"]["maximum"] == 10000
    assert params["pageSize"]["schema"]["default"] == 10
    assert params["pageSize"]["schema"]["minimum"] == 1
    assert params["pageSize"]["schema"]["maximum"] == 100