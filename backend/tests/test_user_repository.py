"""用户数据访问层的隔离单元测试"""

from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.user import UserRepository


@pytest.mark.asyncio
@pytest.mark.parametrize("exists", [True, False])
async def test_get_by_id(exists: bool) -> None:
    """主键查询命中与不存在时都返回正确结果"""
    session = AsyncMock(spec=AsyncSession)
    expected = User(id=1, username="reader_01") if exists else None
    session.get.return_value = expected
    repository = UserRepository(session)

    result = await repository.get_by_id(1)

    assert result is expected
    session.get.assert_awaited_once_with(User, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("exists", [True, False])
async def test_get_by_username(exists: bool) -> None:
    """用户名查询使用正确的表和绑定参数"""
    session = AsyncMock(spec=AsyncSession)
    expected = User(id=1, username="reader_01") if exists else None
    session.scalar.return_value = expected
    repository = UserRepository(session)

    result = await repository.get_by_username("reader_01")

    assert result is expected
    session.scalar.assert_awaited_once()
    statement = session.scalar.await_args.args[0]
    assert statement.column_descriptions[0]["entity"] is User
    assert statement.whereclause.compare(User.username == "reader_01")


@pytest.mark.asyncio
async def test_create_flushed_without_commit() -> None:
    """新增用户刷新字段，并把提交权保留给上层"""
    session = AsyncMock(spec=AsyncSession)
    repository = UserRepository(session)

    user = await repository.create(
        username="reader_01",
        password_hash="fake_hash",
        nickname="新闻读者",
    )

    assert isinstance(user, User)
    assert user.username == "reader_01"
    assert user.password_hash == "fake_hash"
    assert user.nickname == "新闻读者"
    session.add.assert_called_once_with(user)
    session.flush.assert_awaited_once_with()
    session.refresh.assert_awaited_once_with(user)
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_create_propagates_flush_failure() -> None:
    """写入失败后不吞掉异常，也不擅自提交事务。"""
    session = AsyncMock(spec=AsyncSession)
    session.flush.side_effect = RuntimeError("模拟写入失败")
    repository = UserRepository(session)

    with pytest.raises(RuntimeError, match="模拟写入失败"):
        await repository.create(
            username="reader_01",
            password_hash="fake_hash",
            nickname="新闻读者",
        )

    session.refresh.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_not_called()
