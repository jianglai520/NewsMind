"""用户数据访问层"""

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    """在外部传入的会话中访问用户数据"""

    def __init__(self, session: AsyncSession) -> None:
        """
        初始化访问数据对象。

        Args:
            session: 当前业务使用的异步数据库会话
        """
        self.session = session

    async def get_by_id(self, user_id: int) -> User | None:
        """
        按主键查询用户

        Args:
            user_id: 用户主键

        Returns:
            用户对象，不存在时返回 None
        """
        return await self.session.get(User, user_id)

    async def get_by_username(self, username: str) -> User | None:
        """
        按照用户名查询用户

        Args:
            username: 待查询的用户名

        Returns:
            用户对象，不存在时返回 None
        """
        statement = select(User).where(User.username == username)
        return await self.session.scalar(statement)

    async def create(
        self,
        *,
        username: str,
        password_hash: str,
        nickname: str,
    ) -> User:
        """
        新增用户并刷新字段，但不提交事务

        Args:
            username: 用户名
            password_hash: 已由上层生成的密码哈希
            nickname: 昵称

        Returns:
            包含数据库生成字段的用户对象

        Raises:
            sqlalchemy.exc.IntegrityError: 唯一约束等数据库约束被违反
        """
        user = User(username=username, password_hash=password_hash, nickname=nickname)
        self.session.add(user)
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def update_password_if_version(
        self,
        *,
        user_id: int,
        expected_version: int,
        password_hash: str,
    ) -> bool:
        """
        仅在用户仍启用且版本匹配时更新密码，不提交事务。

        Args:
            user_id: 已认证用户的主键
            expected_version: 验证旧密码时读取的版本
            password_hash: 新密码哈希，不接受明文

        Returns:
            是否恰好更新了一位用户
        """
        statement = (
            update(User)
            .where(
                User.id == user_id,
                User.is_active.is_(True),
                User.token_version == expected_version,
            )
            .values(
                password_hash=password_hash,
                token_version=User.token_version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        result = await self.session.execute(statement)
        return result.rowcount == 1
