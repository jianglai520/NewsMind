"""个人资料输入、事务和接口权限边界测试。"""

from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_user_service
from app.api.user import router
from app.core.database import get_db
from app.core.exception_handlers import register_exception_handlers
from app.models.user import User
from app.schemas.user import UserProfileUpdate
from app.services.user import UserService


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"nickname": None},
        {"nickname": "  "},
        {"nickname": "x" * 51},
        {"bio": "x" * 501},
        {"userId": 99, "bio": "test"},
    ],
)
def test_profile_rejects_invalid_input(payload: dict[str, object]) -> None:
    """拒绝无效字段和试图指定其他用户的请求"""
    with pytest.raises(ValidationError):
        UserProfileUpdate.model_validate(payload)


def test_profile_distinguished_missing_and_null() -> None:
    """只传 bio = null 时不修改未传入的昵称"""
    data = UserProfileUpdate(bio=None)
    assert data.model_dump(exclude_unset=True) == {"bio": None}


@pytest.mark.asyncio
@pytest.mark.parametrize("bio", ["新简介", None])
async def test_profile_updates_only_supplied_fields(bio: str | None) -> None:
    """更新或清空简介时，不覆盖昵称与密码哈希"""
    session = AsyncMock(spec=AsyncSession)
    service = UserService(session)
    user = User(id=42, nickname="原昵称", bio="旧简介", password_hash="fake-hash")

    result = await service.update_profile(user, UserProfileUpdate(bio=bio))

    assert result is user
    assert user.bio == bio
    assert user.nickname == "原昵称"
    assert user.password_hash == "fake-hash"
    session.flush.assert_awaited_once_with()
    session.refresh.assert_awaited_once_with(user)
    session.commit.assert_awaited_once_with()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_profile_rolls_back_on_failure() -> None:
    """写库失败回滚且不伪装成成功"""
    session = AsyncMock(spec=AsyncSession)
    session.flush.side_effect = RuntimeError("模拟写入失败")
    service = UserService(session)

    with pytest.raises(RuntimeError, match="模拟写入失败"):
        await service.update_profile(User(id=42), UserProfileUpdate(bio="新简介"))

    session.commit.assert_not_called()
    session.rollback.assert_awaited_once_with()


@pytest.fixture
def profile_service() -> AsyncMock:
    """模拟更新服务，使用固定用户作为返回值"""
    instance = AsyncMock(spec=UserService)
    user = User(
        id=42,
        username="reader_01",
        nickname="新闻读者",
        bio="新简介",
        password_hash="fake-hash",
        is_active=True,
        created_at=datetime.now(UTC),
        token_version=0,
    )
    instance.update_profile.return_value = user

    return instance


@pytest.fixture
def profile_client(profile_service: AsyncMock) -> Iterator[TestClient]:
    """保留鉴权入口，但将解码和会话替换为测试对象"""
    from unittest.mock import patch

    session = AsyncMock(spec=AsyncSession)
    session.get.return_value = profile_service.update_profile.return_value
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: session
    app.dependency_overrides[get_user_service] = lambda: profile_service
    with (
        patch("app.api.deps.decode_access_token", return_value={"sub": "42", "ver": 0}),
        TestClient(app, raise_server_exceptions=False) as client,
    ):
        yield client


def test_profile_api_updates_authenticated_user(
    profile_client: TestClient, profile_service: AsyncMock
) -> None:
    """路由只把已认证用户对象交给服务"""
    response = profile_client.put(
        "/api/user/update",
        json={"bio": "新简介"},
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["id"] == 42
    assert "fake-hash" not in response.text
    profile_service.update_profile.assert_awaited_once()
    user, data = profile_service.update_profile.await_args.args
    assert user is profile_service.update_profile.return_value
    assert data.bio == "新简介"


def test_profile_api_requires_login(
    profile_client: TestClient, profile_service: AsyncMock
) -> None:
    """未登录不允许修改资料。"""
    response = profile_client.put("/api/user/update", json={"bio": "新简介"})
    assert response.status_code == 401
    profile_service.update_profile.assert_not_called()


def test_profile_api_rejects_target_user_id(
    profile_client: TestClient, profile_service: AsyncMock
) -> None:
    """不允许指定其他用户 ID 来绕过身份边界。"""
    response = profile_client.put(
        "/api/user/update",
        json={"userId": 99, "bio": "新简介"},
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 422
    profile_service.update_profile.assert_not_called()
