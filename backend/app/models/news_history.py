"""每位用户对每篇新闻的最近一次浏览记录。"""

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def utc_now_naive() -> datetime:
    """返回 UTC 无时区时间，作为首次插入的默认浏览时间。"""
    return datetime.now(UTC).replace(tzinfo = None)

class NewsHistory(Base):
    """同一个用户同一新闻只保留一行，不保存逐次浏览时间。"""

    __tablename__ = "news_histories"
    __table_args__ = (
        UniqueConstraint("user_id", "news_id", name = "uq_news_histories_user_news"),
        Index("ix_news_histories_user_viewed_id", "user_id", "last_viewed_at", "id"),
        Index("ix_news_histories_news_id", "news_id"),
    )

    id: Mapped[int] = mapped_column(primary_key = True, autoincrement = True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete = "CASCADE"), nullable = False, comment = "浏览用户 ID"
    )
    news_id: Mapped[int] = mapped_column(
        ForeignKey("news.id", ondelete = "CASCADE"), nullable = False, comment = "被浏览用户ID"
    )
    last_viewed_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable = False,
        default = utc_now_naive,
        comment = "最近浏览时间，UTC 无时区",
    )