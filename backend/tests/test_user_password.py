"""修改密码的输入、条件写入、事务和 HTTP 链路测试。"""

from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import and_
from sqlalchemy.dialects import mysql
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_user_service
from app.api.user import router
from app.core.config import settings
from app.core.database import get_db
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import AuthenticationRequiredError, PasswordChangeError
from app.core.security import create_access_token, hash_password
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import UserPasswordChange
from app.services.user import UserService


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"oldPassword": "", "newPassword": "new-demo-456"},
        {"oldPassword": "old-demo-123", "newPassword": "short"},
        {"oldPassword": "old-demo-123", "newPassword": "x" * 129},
        {"oldPassword": "old-demo-123", "newPassword": "old-demo-123"},
        {"oldPassword": "old-demo-123", "newPassword": None},
        {"oldPassword": "old-demo-123", "newPassword": "new-demo-456", "userId": 99},
        {
            "oldPassword": "old-demo-123",
            "newPassword": "new-demo-456",
            "tokenVersion": 7,
        },
    ],
)
def test_password_schema_rejects_invalid_input(payload: dict[str, object]) -> None:
    """拒绝非法密码和客户端指定身份或版本。"""
    with pytest.raises(ValidationError):
        UserPasswordChange.model_validate(payload)


def test_password_schema_supports_aliases_without_stripping() -> None:
    """支持驼峰输入，保留密码中的空格。"""
    data = UserPasswordChange.model_validate(
        {"oldPassword": " old-demo-123 ", "newPassword": " new-demo-456 "}
    )
    assert data.old_password == " old-demo-123 "
    assert data.new_password == " new-demo-456 "
    assert "old-demo-123" not in repr(data)
    assert "new-demo-456" not in repr(data)


@pytest.mark.asyncio
@pytest.mark.parametrize("rowcount", [0, 1])
async def test_password_repository_uses_conditional_update(rowcount: int) -> None:
    """检查条件更新与数据库表达式递增，不访问真实数据库。"""
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = Mock(rowcount=rowcount)
    repository = UserRepository(session)
    changed = await repository.update_password_if_version(
        user_id=42, expected_version=3, password_hash="new-fake-hash"
    )
    assert changed is (rowcount == 1)
    session.execute.assert_awaited_once()
    statement = session.execute.await_args.args[0]
    assert statement.whereclause.compare(
        and_(User.id == 42, User.is_active.is_(True), User.token_version == 3)
    )
    compiled = statement.compile(dialect=mysql.dialect())
    assert "token_version=(users.token_version+" in str(compiled).replace(" ", "")
    assert compiled.params["password_hash"] == "new-fake-hash"
    assert statement.get_execution_options()["synchronize_session"] is False
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.fixture
def password_user() -> User:
    """提供完整模拟用户，密码哈希仅用于隔离单元测试。"""
    return User(
        id=42,
        username="reader_01",
        nickname="新闻读者",
        password_hash="old-fake-hash",
        token_version=3,
        is_active=True,
        created_at=datetime.now(UTC),
    )


@pytest.fixture
def password_service(monkeypatch: pytest.MonkeyPatch) -> UserService:
    """替换 Repository 和哈希计算，保留真实 Service 事务逻辑。"""
    service = UserService(AsyncMock(spec=AsyncSession))
    service.repository = AsyncMock(spec=UserRepository)
    service.repository.update_password_if_version.return_value = True
    monkeypatch.setattr("app.services.user.verify_password", Mock(return_value=True))
    monkeypatch.setattr(
        "app.services.user.hash_password", Mock(return_value="new-fake-hash")
    )
    return service


@pytest.mark.asyncio
async def test_password_service_commits_once(
    password_service: UserService, password_user: User
) -> None:
    """验证旧密码后写入新哈希，并由 Service 提交一次。"""
    from app.services.user import hash_password as hash_mock
    from app.services.user import verify_password as verify_mock

    result = await password_service.change_password(
        password_user,
        UserPasswordChange(old_password="old-demo-123", new_password="new-demo-456"),
    )
    assert result is None
    verify_mock.assert_called_once_with("old-demo-123", "old-fake-hash")
    hash_mock.assert_called_once_with("new-demo-456")
    password_service.repository.update_password_if_version.assert_awaited_once_with(
        user_id=42, expected_version=3, password_hash="new-fake-hash"
    )
    password_service.session.commit.assert_awaited_once_with()
    password_service.session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_password_service_rejects_wrong_old_password(
    password_service: UserService, password_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """旧密码错误时不计算新哈希，不写入，也不提交。"""
    hash_mock = Mock()
    monkeypatch.setattr("app.services.user.verify_password", Mock(return_value=False))
    monkeypatch.setattr("app.services.user.hash_password", hash_mock)
    with pytest.raises(PasswordChangeError):
        await password_service.change_password(
            password_user,
            UserPasswordChange(
                old_password="wrong-demo-123", new_password="new-demo-456"
            ),
        )
    hash_mock.assert_not_called()
    password_service.repository.update_password_if_version.assert_not_called()
    password_service.session.commit.assert_not_called()
    password_service.session.rollback.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_password_service_rejects_concurrent_version_change(
    password_service: UserService, password_user: User
) -> None:
    """条件未匹配时回滚，防止覆盖其他请求刚更新的密码。"""
    password_service.repository.update_password_if_version.return_value = False
    with pytest.raises(AuthenticationRequiredError):
        await password_service.change_password(
            password_user,
            UserPasswordChange(
                old_password="old-demo-123", new_password="new-demo-456"
            ),
        )
    password_service.session.commit.assert_not_called()
    password_service.session.rollback.assert_awaited_once_with()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["update", "commit"])
async def test_password_service_rolls_back_and_propagates_failure(
    password_service: UserService, password_user: User, failure: str
) -> None:
    """执行或提交异常均回滚，并向上抛出原异常。"""
    error = RuntimeError("模拟改密事务失败")
    operation = (
        password_service.repository.update_password_if_version
        if failure == "update"
        else password_service.session.commit
    )
    operation.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await password_service.change_password(
            password_user,
            UserPasswordChange(
                old_password="old-demo-123", new_password="new-demo-456"
            ),
        )
    assert captured.value is error
    password_service.session.rollback.assert_awaited_once_with()
    if failure == "update":
        password_service.session.commit.assert_not_called()


@pytest.fixture
def password_api(
    password_user: User, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[TestClient, AsyncMock]]:
    """保留真实 JWT 鉴权，模拟业务服务和数据库。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-password-key-" * 4)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = password_user
    service = AsyncMock(spec=UserService)
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_user_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, service


def test_password_api_success_passes_authenticated_user(
    password_api: tuple[TestClient, AsyncMock], password_user: User
) -> None:
    """成功响应不含令牌或哈希，目标身份来自鉴权。"""
    client, service = password_api
    token = create_access_token("42", token_version=3)
    response = client.put(
        "/api/user/password",
        json={"oldPassword": "old-demo-123", "newPassword": "new-demo-456"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "code": 200,
        "message": "密码修改成功，请重新登录",
        "data": None,
    }
    service.change_password.assert_awaited_once()
    user, data = service.change_password.await_args.args
    assert user is password_user
    assert data.old_password == "old-demo-123"
    assert data.new_password == "new-demo-456"


def test_password_api_requires_login(
    password_api: tuple[TestClient, AsyncMock],
) -> None:
    """未登录不能改密。"""
    client, service = password_api
    response = client.put(
        "/api/user/password",
        json={"oldPassword": "old-demo-123", "newPassword": "new-demo-456"},
    )
    assert response.status_code == 401
    service.change_password.assert_not_called()


@pytest.mark.parametrize("field", ["userId", "tokenVersion", "passwordHash"])
def test_password_api_rejects_extra_fields(
    password_api: tuple[TestClient, AsyncMock], field: str
) -> None:
    """拒绝客户端指定身份或内部安全字段，错误响应不回显输入。"""
    client, service = password_api
    token = create_access_token("42", token_version=3)
    response = client.put(
        "/api/user/password",
        json={"oldPassword": "old-demo-123", "newPassword": "new-demo-456", field: 99},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422
    assert "old-demo-123" not in response.text
    assert "new-demo-456" not in response.text
    service.change_password.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status", "message"),
    [
        (PasswordChangeError("不应回显的输入"), 400, "旧密码错误"),
        (AuthenticationRequiredError(), 401, "请登录或重新登录"),
        (RuntimeError("内部故障详情"), 500, None),
    ],
)
def test_password_api_maps_errors_without_leaking_details(
    password_api: tuple[TestClient, AsyncMock],
    error: Exception,
    status: int,
    message: str | None,
) -> None:
    """区分业务错误、身份过期与内部故障。"""
    client, service = password_api
    service.change_password.side_effect = error
    token = create_access_token("42", token_version=3)
    response = client.put(
        "/api/user/password",
        json={"oldPassword": "old-demo-123", "newPassword": "new-demo-456"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == status
    if message is not None:
        assert response.json()["message"] == message
        assert response.json()["code"] == status
    assert "不应回显的输入" not in response.text
    assert "内部故障详情" not in response.text


def test_password_change_revokes_old_token_and_allows_new_login(
    password_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """真实 JWT 和哈希链路；数据库更新为模拟，不连接 MySQL。"""
    monkeypatch.setattr(settings, "jwt_secret_key", "test-password-flow-key-" * 4)
    monkeypatch.setattr(settings, "jwt_algorithm", "HS256")
    password_user.password_hash = hash_password("old-demo-123")
    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = password_user
    session.scalar.return_value = password_user

    async def simulate_update(statement: object) -> Mock:
        """仅模拟成功持久化，用于后续请求读取新状态。"""
        password_user.password_hash = statement.compile().params["password_hash"]
        password_user.token_version += 1
        return Mock(rowcount=1)

    session.execute.side_effect = simulate_update
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    old_token = create_access_token("42", token_version=3)
    with TestClient(app) as client:
        changed = client.put(
            "/api/user/password",
            json={"oldPassword": "old-demo-123", "newPassword": "new-demo-456"},
            headers={"Authorization": f"Bearer {old_token}"},
        )
        assert changed.status_code == 200
        assert password_user.token_version == 4
        session.commit.assert_awaited_once_with()
        old_info = client.get(
            "/api/user/info", headers={"Authorization": f"Bearer {old_token}"}
        )
        assert old_info.status_code == 401
        old_login = client.post(
            "/api/user/login",
            json={"username": "reader_01", "password": "old-demo-123"},
        )
        assert old_login.status_code == 401
        new_login = client.post(
            "/api/user/login",
            json={"username": "reader_01", "password": "new-demo-456"},
        )
        assert new_login.status_code == 200
        new_token = new_login.json()["data"]["token"]
        new_info = client.get(
            "/api/user/info", headers={"Authorization": f"Bearer {new_token}"}
        )
        assert new_info.status_code == 200
        assert "passwordHash" not in new_info.json()["data"]
        assert "tokenVersion" not in new_info.json()["data"]


def test_real_app_mounts_password_route() -> None:
    """真实应用必须挂载受 Bearer 保护的改密接口。"""
    from app.main import app

    operation = app.openapi()["paths"]["/api/user/password"]["put"]
    assert operation["security"] == [{"HTTPBearer": []}]
