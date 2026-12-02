"""新闻与分类数据访问层"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only
from sqlalchemy.sql.elements import ColumnElement

from app.models.news import News, NewsCategory


class NewsRepository:
    """使用外部传入的会话查询新闻业务数据。"""

    def __init__(self, session: AsyncSession) -> None:
        """
        初始化数据访问对象

        Args:
            session: 当前请求的数据库会话。
        """
        self.session = session

    async def list_active_categories(self) -> list[NewsCategory]:
        """
        查询启用分类，按排序值和主键升序返回。

        Returns:
            已启用的分类列表；没有匹配项时为空列表。
        """
        statement = (
            select(NewsCategory)
            .where(NewsCategory.is_active.is_(True))
            .order_by(NewsCategory.sort_order.asc(), NewsCategory.id.asc())
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    @staticmethod
    def _public_news_filters(
        category_id: int, as_of: datetime
    ) -> tuple[ColumnElement[bool], ...]:
        """
        为列表和计数增加指定分类条件。

        Args:
            category_id: 分类主键
            as_of: 本次查询使用的 UTC 无时区时间。

        Returns:
            分类条件与共享公开条件
        """
        return (
            News.category_id == category_id,
            *NewsRepository._public_visibility_filters(as_of),
        )

    async def count_public_news(self, *, category_id: int, as_of: datetime) -> int:
        """
        统计指定分类的可见新闻。

        Args:
            category_id: 分类主键
            as_of: 本次查询使用的 UTC 无时区时间。

        Returns:
            满足公开条件的新闻总数。
        """
        statement = (
            select(func.count(News.id))
            .select_from(News)
            .join(NewsCategory, News.category_id == NewsCategory.id)
            .where(*self._public_news_filters(category_id, as_of))
        )
        total = await self.session.scalar(statement)
        return int(total or 0)

    async def list_public_news(
        self, *, category_id: int, offset: int, limit: int, as_of: datetime
    ) -> list[News]:
        """
        按稳定顺序查询公开新闻卡片，不读取正文。

        Args:
            category_id: 分类主键
            offset: 跳过的记录数
            limit: 本页最大记录数
            as_of: 本次查询使用的 UTC 无时区时间

        Returns:
            仅加载卡片所需字段的新闻对象列表。
        """
        statement = (
            select(News)
            .join(NewsCategory, News.category_id == NewsCategory.id)
            .where(*self._public_news_filters(category_id, as_of))
            .options(
                load_only(
                    News.id,
                    News.title,
                    News.description,
                    News.image_url,
                    News.author,
                    News.category_id,
                    News.views,
                    News.publish_time,
                    raiseload=True,
                )
            )
            .order_by(News.publish_time.desc(), News.id.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())

    @staticmethod
    def _public_visibility_filters(
        as_of: datetime,
    ) -> tuple[ColumnElement[bool], ...]:
        """
        构造列表与详情公用的公开可见性规则。

        Args:
            as_of: 当前查询使用的是 UTC 的过滤条件

        Returns:
            不含具体分类或新闻 ID 的过滤条件
        """
        return (
            News.status == "published",
            News.publish_time.is_not(None),
            News.publish_time <= as_of,
            NewsCategory.is_active.is_(True),
        )

    async def get_public_news_by_id(
        self, *, news_id: int, as_of: datetime
    ) -> News | None:
        """
        按 ID 查询公开新闻，包含正文

        Args:
            news_id: 新闻主键。
            as_of: 当前查询使用的 UTC 无时区时间。

        Returns:
            可见新闻对象，不存在或不可见时为 None。
        """
        statement = (
            select(News)
            .join(NewsCategory, News.category_id == NewsCategory.id)
            .where(News.id == news_id, *self._public_visibility_filters(as_of))
        )
        return await self.session.scalar(statement)
