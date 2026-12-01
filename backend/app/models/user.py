"""用户ORM模型"""

# 这是数据持久层的一个ORM模型文件，职责是 把python类映射称数据库 users 表，是后端业务代码与数据库之间的桥梁

from sqlalchemy import Boolean, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

"""
Boolean: SQLAlchemy 布尔列类型，映射到数据库 boolean / tinyint(1) / bit等（不同数据库的实际落型不同）
String: 变长字符串列类型，对应数据库 varchar(n)，注意：n为最大字符数
text: 把原生SQL片段包装称可执行表达式，用于 server_default 等场景
Mapped/mapped_column: 2.0风格的类型注解 + 列定义
Base / TimestampMixin: 定义的基类与时间戳混入
"""
from app.models.base import Base, TimestampMixin

# 定义了一个继承自 Base（ORM基类）和 TimestampMixin（时间戳混入）的 User 模型，映射到数据库的 users 表。
"""
python中的MRO（方法解析顺序）是从左到右。
TimestampMixin 不含 __tablename__、不含主键，它只是一个“列定义片段”，只贡献created_at / updated_at
Base才提供真正的ORM元数据机制（metadata、映射注册、__table__生成）；
把Mixin放到前面，能让它的 created_at updated_at 列正常合并进 User 的映射表，同时不影响 Base 的元数据收集
"""


class User(TimestampMixin, Base):
    """系统用户。"""

    __tablename__ = "users"  # 显式指定表名 users

    # 主键字段
    # id 为主键，自增, primary_key意味着该列 not null，所以不用写 nullable = False
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 业务字段
    # 用户名
    username: Mapped[str] = mapped_column(
        String(50), unique=True, index=True, nullable=False, comment="用户名"
    )

    # 密码哈希（注意：永远不保存明文密码）
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="密码哈希"
    )

    # 昵称
    nickname: Mapped[str] = mapped_column(String(50), nullable=False, comment="昵称")

    # 头像地址
    avatar: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="头像地址"
    )

    # 个人简介
    bio: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="个人简介"
    )

    # 是否启用
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("1"),
        comment="是否启用",  # 数据库层的默认值是整数1，映射到Python/ORM层就是 True,即新用户默认是启用的
    )

    token_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
        comment="访问令牌版本号",
    )
