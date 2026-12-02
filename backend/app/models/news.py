"""新闻分类与新闻 ORM 模型"""

from __future__ import annotations

"""
from __future__ import annotations
它让所有类型注解延迟求值（python的一个编译器指令，不是显式使用的）
在下面代码作用：本文件所有类型注解，定义时不再求值，而是原样存成字符串。

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
Boolean: 布尔类型(is_active)
DateTime: 日期时间(publish_time)
ForeignKey: 外键约束(category_id)
Index: 复合索引约束
String: 变长字符串（需指定长度）
Text: 长文本
text: 把SQL原生表达式包成可执行对象,eg: text("1")
"""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

# Mapped -- 类型注解容器； mapped_column 真正创建数据库列； relationship 定义表之间的对象关系
from app.models.base import Base, TimestampMixin


# 依旧 TimestampMixin在前，Base在后，Mixin提供字段，Base提供声明式能力
class NewsCategory(TimestampMixin, Base):
    """新闻分类"""

    __tablename__ = "news_categories"

    # 主键，唯一，自增
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # 唯一、非空
    name: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, comment="分类名称"
    )

    # 唯一、非空
    slug: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, comment="分类标识"
    )

    # 非空，默认值0
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", comment="排序值"
    )

    # 非空，默认1
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("1"), comment="是否启用"
    )

    # 反向关系，拿到该分类下所有新闻
    news_list: Mapped[list[News]] = relationship(back_populates="category")   # 此时 News类还没有定义，没有一开始的导入就会报 NameError


class News(TimestampMixin, Base):
    """新闻正文"""

    __tablename__ = "news"
    # 复合索引
    """
    此处的复合索引(category, status, publish_time)遵循最左前缀法则：
    1）先按照 category_id 过滤（分类页）
    2）再按照 status 过滤（只看已经发布）
    3）最后 publish_time 直接排序，避免 filesort
    """
    __table_args__ = (
        Index(
            "ix_news_category_status_publish_time",
            "category_id",
            "status",
            "publish_time",
        ),
    )

    # 主键，自增
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # 非空
    title: Mapped[str] = mapped_column(String(255), nullable=False, comment="标题")

    description: Mapped[str | None] = mapped_column(Text, nullable=True, comment="摘要")
    content: Mapped[str] = mapped_column(LONGTEXT, nullable=False, comment="正文")
    image_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="封面地址"
    )
    author: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="作者"
    )
    source_name: Mapped[str | None] = mapped_column(
        String(100), nullable=True, comment="来源名称"
    )
    source_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="原文地址"
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("news_categories.id", ondelete="RESTRICT"),
        nullable=False,
        comment="分类 ID",
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="draft", comment="状态"
    )
    views: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", comment="浏览量"
    )
    publish_time: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, index=True, comment="发布时间"
    )
    category: Mapped[NewsCategory] = relationship(back_populates="news_list")
