"""浏览历史卡片与分页的公开响应结构。"""

from datetime import UTC, datetime

from pydantic import Field, field_validator

from app.schemas.base import ApiSchema
from app.schemas.news import NewsListItem


class NewsHistoryItem(NewsListItem):
    """新闻卡片附带当前用户的最近浏览时间，不暴露内部关系。"""

    last_viewed_at: datetime

    @field_validator("last_viewed_at")
    @classmethod
    def normalize_last_viewed_at(cls, value: datetime) -> datetime:
        """
        按约定 UTC 的数据库浏览时间转换为带 UTC 时区时间。

        Args:
            value: 数据库时间或已带时区的输入时间

        Returns:
            带 UTC 时区的最近浏览时间.
        """
        if value.tzinfo is None:
            return value.replace(tzinfo = UTC)
        return value.astimezone(UTC)

class NewsHistoryPage(ApiSchema):
    """以 list、total、hasMore 输出当前用户可见的历史分页。"""
    items: list[NewsHistoryItem] = Field(serialization_alias = "list")
    total: int
    has_more: bool