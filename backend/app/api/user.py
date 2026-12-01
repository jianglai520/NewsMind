"""用户注册户登录 HTTP 接口。"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_current_user, get_user_service
from app.models.user import User
from app.schemas.base import ApiResponse
from app.schemas.user import (
    UserAuthData,
    UserLogin,
    UserPasswordChange,
    UserProfileUpdate,
    UserPublic,
    UserRegister,
)
from app.services.user import UserService

router = APIRouter(prefix="/api/user", tags=["用户"])
UserServiceDep = Annotated[UserService, Depends(get_user_service)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]


@router.post("/register", response_model=ApiResponse[UserAuthData])
async def register(
    data: UserRegister, service: UserServiceDep
) -> ApiResponse[UserAuthData]:
    """
    注册成功后返回访问令牌

    Args:
        data: 注册请求
        service: 当前请求的用户服务

    Returns:
        令牌和用户公开信息
    """
    user = await service.register(data)
    return ApiResponse(message="注册成功", data=service.build_auth_data(user))


@router.post("/login", response_model=ApiResponse[UserAuthData])
async def login(data: UserLogin, service: UserServiceDep) -> ApiResponse[UserAuthData]:
    """
    验证账号并返回登录数据

    Args:
        data: 登录请求
        service: 当前请求的用户服务

    Returns:
        令牌和用户公开信息
    """
    auth_data = await service.login(data)
    return ApiResponse(message="登录成功", data=auth_data)


@router.get("/info", response_model=ApiResponse[UserPublic])
async def get_user_info(user: CurrentUserDep) -> ApiResponse[UserPublic]:
    """
    获取当前已认证用户的公开信息

    Args:
        user: 通过鉴权依赖解析的当前用户

    Returns:
        不包含密码哈希的用户信息。
    """
    return ApiResponse(
        message="获取用户信息成功",
        data=UserPublic.model_validate(user),
    )


@router.put("/update", response_model=ApiResponse[UserPublic])
async def update_user_profile(
    data: UserProfileUpdate, user: CurrentUserDep, service: UserServiceDep
) -> ApiResponse[UserPublic]:
    """
    修改当前用户资料

    Args:
        data: 昵称或简介更新请求
        user: 鉴权得到的当前用户
        service: 当前请求的用户服务

    Returns:
        更新后的用户公开信息
    """
    updated = await service.update_profile(user, data)
    return ApiResponse(message="更新资料成功", data=UserPublic.model_validate(updated))


@router.put("/password", response_model=ApiResponse[None])
async def change_user_password(
    data: UserPasswordChange, user: CurrentUserDep, service: UserServiceDep
) -> ApiResponse[None]:
    """
    修改已认证用户密码，成功后要求重新登录。

    Args:
        data: 新旧密码请求。
        user: 鉴权依赖取得的当前用户
        service: 当前请求的用户服务

    Returns:
        不包含密码、哈希或新令牌的成功响应。
    """
    await service.change_password(user, data)
    return ApiResponse(message="密码修改成功，请重新登录", data=None)
