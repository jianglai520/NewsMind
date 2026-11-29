"""用户ORM模型"""

from sqlalchemy import Boolean, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class User(TimestampMixin, Base):
    """系统用户。"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False, comment="用户名"
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="密码哈希"
    )
    nickname: Mapped[str] = mapped_column(String(50), nullable=False, comment="昵称")
    avatar: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="头像地址"
    )
    bio: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="个人简介"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("1"), comment="是否启用"
    )
