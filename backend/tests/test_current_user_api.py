"""Bearer 鉴权和当前用户接口测试"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.user import router
from app.core.config import settings
from app.core.database import get_db
from app.core.exception_handlers import register_exception_handlers
from app.core.security import create_access_token
from app.models.user import User


@pytest.fixture
def session() -> AsyncMock:
    """模拟用户查询，不访问真实数据库。"""
    instance = AsyncMock(spec=AsyncSession)
    instance.get.return_value = User(
        id=42,
        username="reader_01",
        nickname="新闻读者",
        password_hash="fake-hash",
        is_active=True,
        created_at=datetime.now(UTC),
        token_version=0,
    )
    return instance


@pytest.fixture
def client(session: AsyncMock, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """替换数据库和签名配置，但保留真实鉴权链路。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-signing-key-" * 4)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_current_user_success(client: TestClient, session: AsyncMock) -> None:
    """有效 JWT 查库后返回当前用户，过滤密码哈希。"""
    token = create_access_token("42", token_version = 0)
    response = client.get(
        "/api/user/info", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["id"] == 42
    assert "createdAt" in body["data"]
    assert "passwordHash" not in body["data"]
    assert "fake-hash" not in response.text
    session.get.assert_awaited_once_with(User, 42)
    session.commit.assert_not_called()


@pytest.mark.parametrize("authorization", [None, "Basic test", "raw-token"])
def test_missing_bearer_is_rejected(
    client: TestClient, session: AsyncMock, authorization: str | None
) -> None:
    """缺失或错误认证格式统一返回 401"""
    headers = {} if authorization is None else {"Authorization": authorization}
    response = client.get("/api/user/info", headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    session.get.assert_not_called()


@pytest.mark.parametrize(
    "reason",
    [
        "expired",
        "wrong_signature",
        "malformed",
        "missing_exp",
        "missing_iat",
        "missing_sub",
        "missing_ver",
        "invalid_sub",
        "zero",
        "out_of_range",
    ],
)
def test_invalid_token_is_rejected(
    client: TestClient, session: AsyncMock, reason: str
) -> None:
    """拒绝过期、错误签名、声明缺失与非法用户 ID。"""
    now = datetime.now(UTC)
    payload = {"sub": "42", "iat": now, "exp": now + timedelta(minutes=5), "ver": 0}
    if reason == "expired":
        payload["exp"] = now - timedelta(minutes=1)
    elif reason.startswith("missing_"):
        payload.pop(reason.removeprefix("missing_"))
    elif reason == "invalid_sub":
        payload["sub"] = "not-an-id"
    elif reason == "zero":
        payload["sub"] = "0"
    elif reason == "out_of_range":
        payload["sub"] = "2147483648"

    key = (
        "wrong-signing-key-" * 4
        if reason == "wrong_signature"
        else settings.jwt_secret_key
    )
    token = jwt.encode(payload, key, algorithm=settings.jwt_algorithm)
    if reason == "malformed":
        token = "not-a-jwt"

    response = client.get(
        "/api/user/info", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == 401
    assert response.json()["data"] is None
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert token not in response.text
    session.get.assert_not_called()


@pytest.mark.parametrize("state", ["missing", "inactive"])
def test_unavailable_user_is_rejected(
    client: TestClient, session: AsyncMock, state: str
) -> None:
    """JWT 有效也不能访问已删除或禁用的用户"""
    if state == "missing":
        session.get.return_value = None
    else:
        session.get.return_value.is_active = False
    token = create_access_token("42", token_version=0)
    response = client.get(
        "/api/user/info", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == 401
    session.get.assert_awaited_once_with(User, 42)


def test_database_failure_is_not_unauthorized(
    client: TestClient, session: AsyncMock
) -> None:
    """数据库故障返回服务错误，而不是冒充鉴权失败。"""
    session.get.side_effect = RuntimeError("internal-db-failure")
    token = create_access_token("42", token_version=0)
    response = client.get(
        "/api/user/info", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 500
    assert "internal-db-failure" not in response.text


def test_real_app_mounts_protected_route() -> None:
    """真实应用挂载 info 路由，并声明 Bearer 安全要求。"""
    from app.main import app

    operation = app.openapi()["paths"]["/api/user/info"]["get"]
    assert operation["security"] == [{"HTTPBearer": []}]


@pytest.mark.parametrize("version", [True, "0", -1, 1.5])
def test_invalid_token_version_is_rejected(
    client: TestClient, session: AsyncMock, version: object
) -> None:
    """拒绝不是非负整数的已签名版本值。"""
    now = datetime.now(UTC)
    payload = {
        "sub": "42",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "ver": version,
    }
    token = jwt.encode(
        payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm
    )
    response = client.get(
        "/api/user/info", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == 401
    session.get.assert_not_called()


def test_version_change_rejects_old_and_accepts_new_token(
    client: TestClient, session: AsyncMock
) -> None:
    """模拟数据库版本递增后，旧令牌失败，新令牌可用。"""
    old_token = create_access_token("42", token_version=0)
    session.get.return_value.token_version = 1
    old_response = client.get(
        "/api/user/info", headers={"Authorization": f"Bearer {old_token}"}
    )
    assert old_response.status_code == 401
    assert old_response.headers["WWW-Authenticate"] == "Bearer"

    new_token = create_access_token("42", token_version=1)
    new_response = client.get(
        "/api/user/info", headers={"Authorization": f"Bearer {new_token}"}
    )

    assert new_response.status_code == 200
    assert new_response.json()["data"]["id"] == 42
    assert "tokenVersion" not in new_response.json()["data"]
