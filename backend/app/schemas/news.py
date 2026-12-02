"""新闻业务的公开响应结构"""

from datetime import UTC, datetime

from pydantic import AliasChoices, Field, field_validator

from app.schemas.base import ApiSchema


class NewsCategoryPublic(ApiSchema):
    """向读者公开的新闻分类"""

    id: int
    name: str
    slug: str


class NewsListItem(ApiSchema):
    """新闻列表卡片，不包含正文和内部状态"""

    id: int
    title: str
    description: str | None = None
    image: str | None = Field(
        default=None, validation_alias=AliasChoices("image_url", "image")
    )
    author: str | None = None
    category_id: int
    views: int
    publish_time: datetime

    @field_validator("publish_time")
    @classmethod
    def normalize_publish_time(cls, value: datetime) -> datetime:
        """
        将约定 UTC 的数据库时间转换为带时区时间

        Args:
            value: 数据库时间或已带时区的输入时间。

        Returns:
            带 UTC 时区的发布时间。
        """
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class NewsListPage(ApiSchema):
    """兼容旧前端的新闻分页响应。"""

    items: list[NewsListItem] = Field(serialization_alias="list")
    total: int
    has_more: bool


class NewsDetail(NewsListItem):
    """公开新闻详情，复用卡片字段与 UTC 时间转换。"""

    content: str
    source_name: str | None = None
    source_url: str | None = None
