"""登录校验与认证响应测试"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidCredentialsError
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import UserLogin
from app.services.user import DUMMY_PASSWORD_HASH, UserService


@pytest.fixture
def user() -> User:
    """返回用于登录校验的模拟用户"""
    return User(
        id=42,
        username="reader_01",
        nickname="新闻读者",
        password_hash="fake-hash",
        is_active=True,
        created_at=datetime.now(UTC),
        token_version=0,
    )


@pytest.fixture
def service() -> UserService:
    """创建不访问数据库的登录服务"""
    instance = UserService(AsyncMock(spec=AsyncSession))
    instance.repository = AsyncMock(spec=UserRepository)
    return instance


@pytest.mark.asyncio
async def test_login_success(
    service: UserService, user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """正确凭据生成 Token, 并且不写入数据库。"""
    service.repository.get_by_username.return_value = user
    verify = Mock(return_value=True)
    sign = Mock(return_value="test-token")
    monkeypatch.setattr("app.services.user.verify_password", verify)
    monkeypatch.setattr("app.services.user.create_access_token", sign)

    result = await service.login(UserLogin(username="reader_01", password="demo-123"))

    assert result.token == "test-token"
    assert result.user_info.id == 42
    service.repository.get_by_username.assert_awaited_once_with("reader_01")
    verify.assert_called_once_with("demo-123", "fake-hash")
    sign.assert_called_once_with("42", token_version=0)
    service.repository.create.assert_not_called()
    service.session.commit.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("reason", ["missing", "password", "inactive"])
async def test_login_rejects_invalid_credentials(
    service: UserService,
    user: User,
    monkeypatch: pytest.MonkeyPatch,
    reason: str,
) -> None:
    """未命中、密码错误、账号禁用均拒绝签发"""
    service.repository.get_by_username.return_value = (
        None if reason == "missing" else user
    )
    user.is_active = reason != "inactive"
    verify = Mock(return_value=reason != "password")
    sign = Mock()
    monkeypatch.setattr("app.services.user.verify_password", verify)
    monkeypatch.setattr("app.services.user.create_access_token", sign)

    with pytest.raises(InvalidCredentialsError, match="用户名或密码错误"):
        await service.login(UserLogin(username="reader_01", password="demo-123"))

    excepted_hash = DUMMY_PASSWORD_HASH if reason == "missing" else "fake-hash"
    verify.assert_called_once_with("demo-123", excepted_hash)
    sign.assert_not_called()
    service.session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_login_propagates_database_failure(
    service: UserService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """数据库故障不伪装成密码错误"""
    error = RuntimeError("模拟查询失败")
    service.repository.get_by_username.side_effect = error
    sign = Mock()
    monkeypatch.setattr("app.services.user.create_access_token", sign)

    with pytest.raises(RuntimeError) as captured:
        await service.login(UserLogin(username="reader_01", password="demo-123"))

    assert captured.value is error
    sign.assert_not_called()


def test_auth_response_users_aliases_and_excludes_hash(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    """认证响应兼容旧前端，并且不泄露哈希。"""
    sign = Mock(return_value="test-token")
    monkeypatch.setattr("app.services.user.create_access_token", sign)

    result = UserService.build_auth_data(user)
    body = result.model_dump(mode="json", by_alias=True)

    assert body["token"] == "test-token"
    assert body["userInfo"]["id"] == 42
    assert "createdAt" in body["userInfo"]
    assert "passwordHash" not in body["userInfo"]
    assert "fake-hash" not in result.model_dump_json(by_alias=True)
    sign.assert_called_once_with("42", token_version=0)
