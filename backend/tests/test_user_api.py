"""注册登录接口的 HTTP 协议与响应边界测试"""

from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import get_user_service
from app.api.user import router
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import InvalidCredentialsError, UserAlreadyExistsError
from app.models.user import User
from app.schemas.user import UserAuthData, UserPublic
from app.services.user import UserService


@pytest.fixture
def service() -> AsyncMock:
    """构造测试服务，不访问数据库。"""
    instance = AsyncMock(spec=UserService)
    user = User(
        id=42,
        username="reader_01",
        nickname="新闻读者",
        password_hash="fake-hash",
        created_at=datetime.now(UTC),
    )
    auth = UserAuthData(token="test-token", user_info=UserPublic.model_validate(user))

    instance.register.return_value = user
    instance.build_auth_data.return_value = auth
    instance.login.return_value = auth
    return instance


@pytest.fixture
def client(service: AsyncMock) -> Iterator[TestClient]:
    """为路由创建隔离应用，覆盖服务依赖"""
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_user_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.mark.parametrize("action", ["register", "login"])
def test_auth_success(client: TestClient, service: AsyncMock, action: str) -> None:
    """成功响应使用旧前端约定且过滤哈希"""
    response = client.post(
        f"/api/user/{action}",
        json={"username": "reader_01", "password": "demo-123"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["token"] == "test-token"
    info = body["data"]["userInfo"]
    assert info["id"] == 42
    assert "createdAt" in info
    assert "passwordHash" not in info
    assert "fake-hash" not in response.text
    method = getattr(service, action)
    method.assert_awaited_once()
    request = method.await_args.args[0]
    assert request.username == "reader_01"
    assert request.password == "demo-123"


@pytest.mark.parametrize(
    ("action", "error", "status_code"),
    [
        ("register", UserAlreadyExistsError("内部原因"), 409),
        ("login", InvalidCredentialsError("内部原因"), 401),
    ],
)
def test_auth_business_error(
    client: TestClient,
    service: AsyncMock,
    action: str,
    error: Exception,
    status_code: int,
) -> None:
    """业务错误使用真实 HTTP 状态,隐藏内部信息。"""
    getattr(service, action).side_effect = error
    response = client.post(
        f"/api/user/{action}", json={"username": "reader_01", "password": "demo-123"}
    )
    assert response.status_code == status_code
    assert response.json()["code"] == status_code
    assert response.json()["data"] is None
    assert "内部原因" not in response.text
    if status_code == 401:
        assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("action", ["register", "login"])
def test_validation_does_not_echo_password(
    client: TestClient, service: AsyncMock, action: str
) -> None:
    """超长密码被拒绝，且响应不回显输入。"""
    value = "sensitive-input-" * 10
    response = client.post(
        f"/api/user/{action}",
        json={"username": "reader_01", "password": value},
    )
    assert response.status_code == 422
    assert response.json()["code"] == 422
    assert value not in response.text
    getattr(service, action).assert_not_called()


def test_unknown_error_is_not_success(client: TestClient, service: AsyncMock) -> None:
    """未知故障不转换成功或凭据错误"""
    service.login.side_effect = RuntimeError("internal-test-failure")
    response = client.post(
        "/api/user/login",
        json={"username": "reader_01", "password": "demo-123"},
    )
    assert response.status_code == 500
    assert "internal-test-failure" not in response.text


def test_real_app_mounts_auth_routes() -> None:
    """真实应用包含两条路由，但不启动其 lifespan"""
    from app.main import app

    paths = app.openapi()["paths"]
    assert "post" in paths["/api/user/register"]
    assert "post" in paths["/api/user/login"]
