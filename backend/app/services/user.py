"""用户注册与认证业务"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.exceptions import (
    AuthenticationRequiredError,
    InvalidCredentialsError,
    PasswordChangeError,
    UserAlreadyExistsError,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.repositories.user import UserRepository
from app.schemas.user import (
    UserAuthData,
    UserLogin,
    UserPasswordChange,
    UserProfileUpdate,
    UserPublic,
    UserRegister,
)

# 未命中用户时仍执行一次哈希验证，减少明显的耗时差异。
DUMMY_PASSWORD_HASH = hash_password("unused-login-password")


class UserService:
    """在当前请求会话中执行业务，并管理注册事务"""

    def __init__(self, session: AsyncSession) -> None:
        """
        初始化用户服务

        Args:
            session: 当前请求独占的异步数据库会话
        """

        self.session = session
        self.repository = UserRepository(session)

    async def register(self, data: UserRegister) -> User:
        """
        注册用户，并提交本次业务事务

        Args:
            data: 已通过 Schema 校验的注册请求。

        Returns:
            已持久化的用户对象。

        Raises:
            UserAlreadyExistsError: 用户名已存在
            sqlalchemy.exc.IntegrityError: 其他数据库完整性约束失败。
        """
        try:
            existing = await self.repository.get_by_username(data.username)
            if existing is not None:
                raise UserAlreadyExistsError("用户名已存在")

            hashed = await run_in_threadpool(hash_password, data.password)
            user = await self.repository.create(
                username=data.username,
                password_hash=hashed,
                nickname=data.nickname or data.username,
            )
            await self.session.commit()
            return user
        except IntegrityError as exc:
            await self.session.rollback()
            if exc.orig.args and exc.orig.args[0] == 1062:
                raise UserAlreadyExistsError("用户名已存在") from exc
            raise
        except Exception:
            await self.session.rollback()
            raise

    async def login(self, data: UserLogin) -> UserAuthData:
        """
        验证账号并返回登录数据。

        Args:
            data: 已校验的登录请求。

        Returns:
            访问令牌和公开用户信息

        Raises:
            InvalidCredentialError: 登录凭据无效或账号不可用。
        """
        user = await self.repository.get_by_username(data.username)
        stored_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        password_valid = await run_in_threadpool(
            verify_password, data.password, stored_hash
        )
        if user is None or not password_valid or not user.is_active:
            raise InvalidCredentialsError("用户名或密码错误")
        return self.build_auth_data(user)

    @staticmethod
    def build_auth_data(user: User) -> UserAuthData:
        """
        为已经通过认证的用户构造登录数据

        Args:
            user: 已持久化且允许登录的用户

        Returns:
            访问令牌和不含密码哈希的公开用户信息
        """
        public_user = UserPublic.model_validate(user)
        token = create_access_token(str(user.id), token_version=user.token_version)
        return UserAuthData(token=token, user_info=public_user)

    async def update_profile(self, user: User, data: UserProfileUpdate) -> User:
        """
        更新已认证用户资料并提交事务。

        Args:
            user: 当前请求会话查询到的已认证用户
            data: 已校验的资料更新请求

        Returns:
            更新后的用户对象
        """
        try:
            changes = data.model_dump(exclude_unset=True)
            if "nickname" in changes:
                user.nickname = changes["nickname"]
            if "bio" in changes:
                user.bio = changes["bio"]
            await self.session.flush()
            await self.session.refresh(user)
            await self.session.commit()
            return user
        except Exception:
            await self.session.rollback()
            raise

    async def change_password(self, user: User, data: UserPasswordChange) -> None:
        """
        验证旧密码，并原子更新哈希和令牌版本。

        Args:
            user: 当前请求会话中的已认证用户
            data: 已校验的改密请求

        Raises:
            PasswordChangeError: 旧密码不匹配。
            AuthenticationRequiredError: 用户状态或版本已经改变
        """
        try:
            user_id = user.id
            excepted_version = user.token_version
            old_hash = user.password_hash
            valid = await run_in_threadpool(
                verify_password, data.old_password, old_hash
            )
            if not valid:
                raise PasswordChangeError("旧密码错误")
            new_hash = await run_in_threadpool(hash_password, data.new_password)
            changed = await self.repository.update_password_if_version(
                user_id=user_id,
                expected_version=excepted_version,
                password_hash=new_hash,
            )
            if not changed:
                raise AuthenticationRequiredError()
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise
