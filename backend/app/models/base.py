"""SQLAlchemy 模型基类与通用字段。"""

from datetime import datetime  # 导入日期时间类型，用户类型注解，不参与实际数据库映射

"""
DateTime：SQLAlchemy的列类型，映射到数据库的 datetime / timestamp
MetaData: 元数据类型，保存所有的表结构、约束、索引的定义
func: SQL函数生成器，func.now() 会渲染称数据库的 current_timestamp等
Mapped: 类型注解标记，告诉ORM这是映射字段
mapped_column: 2.0风格的列定义函数
DeclarativeBase: 声明式基类
"""
from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 让主键、外键和索引名称稳定。
"""
%(table_name)s: 所属表名
%(column_0_name)s: 约束涉及的第一列名
%(referred_table_name): 外键指向的目标表名
%(constraint_name)s: 约束自身的名字
"""

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",   # 索引(index)
    "uq": "uq_%(table_name)s_%(column_0_name)s",   # 唯一约束
    "ck": "ck_%(table_name)s_%(constraint_name)s",   # 检查约束
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",  # 外键
    "pk": "pk_%(table_name)s",  # 主键
}


# DeclarativeBase是SQLAlchemy引入的“声明式”基类。所有的ORM模型都继承它，从而获得类与数据库表的映射能力
class Base(DeclarativeBase):
    """所有 ORM 模型的统一基类"""

    # 覆盖 metadata: DeclarativeBase 默认有一个 metadata 属性。这里替换成了带 naming_convention 的新 MetaData
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# 时间戳混入类
# Mixin（混入类）是一种不继承 Base 的普通python类，只承载可复用的列定义
class TimestampMixin:
    """为业务表提供创建时间和更新时间"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        comment="创建时间",
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,  # 数据库列类型
        nullable=False,  # Not null 不为空
        server_default=func.now(),  # 数据库端默认值。执行 insert 时如果没给这一列，数据库会用 current_timestamp 填充
        onupdate=func.now(),   # ORM 更新时自动刷新更新时间
        comment="更新时间"  # 列注释
    )