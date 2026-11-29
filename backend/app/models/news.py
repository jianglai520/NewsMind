"""新闻分类与新闻 ORM 模型"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class NewsCategory(TimestampMixin, Base):
    """新闻分类"""

    __tablename__ = "news_categories"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, comment="分类名称"
    )
    slug: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, comment="分类标识"
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", comment="排序值"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("1"), comment="是否启用"
    )
    news_list: Mapped[list[News]] = relationship(back_populates="category")


class News(TimestampMixin, Base):
    """新闻正文"""

    __tablename__ = "news"
    __table_args__ = (
        Index(
            "ix_news_category_status_publish_time",
            "category_id",
            "status",
            "publish_time",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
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
