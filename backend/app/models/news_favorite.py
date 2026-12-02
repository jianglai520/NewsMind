"""新闻收藏关系模型"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def utc_now_naive() -> datetime:
    """生成 UTC 无时区时间，供收藏创建时间的插入默认值使用"""
    return datetime.now(UTC).replace(tzinfo = None)

class NewsFavorite(Base):
    """保存用户与新闻的一条收藏关系，不复制新闻正文。"""

    __tablename__ = "news_favorites"
    __table_args__ = (
        UniqueConstraint("user_id", "news_id", name = "uq_news_favorites_user_news"),
        Index("ix_news_favorites_user_created_id", "user_id", "created_at", "id"),
        Index("ix_news_favorites_news_id", "news_id"),
    )

    id: Mapped[int] = mapped_column(primary_key = True, autoincrement = True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete = "CASCADE"), nullable = False, comment = "收藏用户 ID"
    )
    news_id: Mapped[int] = mapped_column(
        ForeignKey("news.id", ondelete = "CASCADE"), nullable = False, comment = "被收藏新闻 ID"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable = False,
        default = utc_now_naive,
        comment = "收藏时间，UTC 无时区",
    )