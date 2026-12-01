"""用户注册业务与事务边界测试"""

from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UserAlreadyExistsError
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import UserRegister
from app.services.user import UserService


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> UserService:
    """
    创建不连接数据库的测试服务

    Args:
        monkeypatch: pytest 提供的临时替换工具。

    Returns:
        已替换的 Repository 与密码哈希的服务。
    """
    session = AsyncMock(spec=AsyncSession)
    instance = UserService(session)
    instance.repository = AsyncMock(spec=UserRepository)
    instance.repository.get_by_username.return_value = None
    monkeypatch.setattr("app.services.user.hash_password", lambda _: "fake-hash")
    return instance


@pytest.mark.asyncio
@pytest.mark.parametrize("nickname", [None, "新闻读者"])
async def test_register_success(service: UserService, nickname: str | None) -> None:
    """注册成功时使用哈希，兜底昵称并提交"""
    data = UserRegister(username="reader_01", password="demo-123", nickname=nickname)
    excepted = User(id=1, username=data.username)
    service.repository.create.return_value = excepted

    result = await service.register(data)

    assert result is excepted
    service.repository.get_by_username.assert_awaited_once_with("reader_01")
    service.repository.create.assert_awaited_once_with(
        username="reader_01",
        password_hash="fake-hash",
        nickname=nickname or "reader_01",
    )
    service.session.commit.assert_awaited_once_with()
    service.session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_register_rejects_existing_username(service: UserService) -> None:
    """提前查到重复用户名时不创建或提交"""
    service.repository.get_by_username.return_value = User(id=1)
    data = UserRegister(username="reader_01", password="demo-123")

    with pytest.raises(UserAlreadyExistsError):
        await service.register(data)

    service.repository.create.assert_not_called()
    service.session.commit.assert_not_called()
    service.session.rollback.assert_awaited_once_with()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_at", ["create", "commit"])
async def test_register_handles_duplicate_key(
    service: UserService, failure_at: str
) -> None:
    """唯一索引冲突时回滚并转换称业务异常"""
    error = IntegrityError("INSERT", {}, Exception(1062, "duplicate key"))
    operation = (
        service.repository.create if failure_at == "create" else service.session.commit
    )
    operation.side_effect = error
    data = UserRegister(username="reader_01", password="demo-123")

    with pytest.raises(UserAlreadyExistsError) as captured:
        await service.register(data)

    assert captured.value.__cause__ is error
    service.session.rollback.assert_awaited_once_with()
    if failure_at == "create":
        service.session.commit.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error",
    [
        IntegrityError("INSERT", {}, Exception(1452, "constraint failure")),
        RuntimeError("模拟连接失败"),
    ],
)
async def test_register_propagates_other_errors(
    service: UserService, error: Exception
) -> None:
    """其他数据库故障回滚后原样抛出"""
    service.repository.create.side_effect = error
    data = UserRegister(username="reader_01", password="demo-123")

    with pytest.raises(type(error)) as captured:
        await service.register(data)

    assert captured.value is error
    service.session.commit.assert_not_called()
    service.session.rollback.assert_awaited_once_with()
