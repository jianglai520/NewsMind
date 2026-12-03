"""新闻收藏数据访问层，不管理事务提交。"""

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only
from sqlalchemy.sql.elements import ColumnElement

from app.models.news import News, NewsCategory
from app.models.news_favorite import NewsFavorite
from app.repositories.news import NewsRepository


class NewsFavoriteRepository:
    """在调用者提供的会话中操作指定用户的收藏关系"""

    def __init__(self, session: AsyncSession) -> None:
        """
        初始化数据访问对象。

        Args:
            session: 当前业务使用的异步数据库会话。
        """
        self.session = session

    async def get_by_user_and_news(self, *, user_id: int, news_id: int):
        """
        按照用户与新闻共同查询，不过滤新闻公开状态。

        Args:
            user_id: 收藏所属用户的主键
            news_id: 被收藏新闻的主键

        Returns:
            对应收藏关系；不存在时返回 None。
        """
        statement = select(NewsFavorite).where(
            NewsFavorite.user_id == user_id,
            NewsFavorite.news_id == news_id,
        )
        return await self.session.scalar(statement)

    async def create(self, *, user_id: int, news_id: int) -> NewsFavorite:
        """
        插入收藏并取得生成字段，不预查、不吞约束错误、不提交。

        Args:
            user_id: 收藏所属用户的主键。
            news_id: 被收藏新闻的主键。

        Returns:
            已 flush、包含主键与创建时间的收藏对象。

        Raises:
            sqlalchemy.ext.IntegrityError: 重复收藏或违反外键约束。
        """
        favorite = NewsFavorite(user_id = user_id, news_id = news_id)
        self.session.add(favorite)
        await self.session.flush()
        return favorite

    async def delete_by_user_and_news(self, *, user_id: int, news_id: int) -> bool:
        """
        删除指定用户的一条收藏，不检查新闻公开状态、不提交。

        Args:
            user_id: 收藏所属用户的主键。
            news_id: 被收藏新闻的主键。

        Returns:
            本次是否实际删除了收藏关系。
        """
        statement = delete(NewsFavorite).where(
            NewsFavorite.user_id == user_id,
            NewsFavorite.news_id == news_id,
        )
        result = await self.session.execute(statement)
        return result.rowcount > 0

    @staticmethod
    def _public_favorite_filters(
            user_id: int, as_of: datetime
    ) -> tuple[ColumnElement[bool], ...]:
        """
        组合当前用户条件与共享新闻公开规则。

        Args:
            user_id: 已认证用户的主键。
            as_of: 本次查询的 UTC 无时区时间。

        Returns:
            计数与列表共同使用的过滤条件。
        """
        return (
            NewsFavorite.user_id == user_id,
            *NewsRepository.public_visibility_filters(as_of),
        )

    async def count_public_favorites(self, *, user_id: int, as_of: datetime) -> int:
        """
        统计当前用户收藏中仍然公开的新闻数量。

        Args:
            user_id: 已认证用户的主键。
            as_of: 本次查询的 UTC 无时区时间。

        Returns:
            当前用户可见的收藏总数。
        """
        statement = (
            select(func.count(NewsFavorite.id))
            .select_from(NewsFavorite)
            .join(News, NewsFavorite.news_id == News.id)
            .join(NewsCategory, News.category_id == NewsCategory.id)
            .where(*self._public_favorite_filters(user_id, as_of))
        )
        total = await self.session.scalar(statement)
        return int(total or 0)

    async def list_public_favorites(self, *, user_id: int, offset: int, limit: int, as_of: datetime) -> list[News]:
        """
        按收藏时间和收藏主键降序分页查询公开新闻卡片。

        Args:
            user_id: 已认证用户的主键。
            offset: 跳过的记录数，由上层计算
            limit: 本页最大记录数，由上层校验
            as_of: 与计数一致的 UTC 无时区时间。

        Returns:
            只加载卡片字段的新闻对象列表，不包含收藏关系对象。
        """
        statement = (
            select(News)
            .select_from(NewsFavorite)
            .join(News, NewsFavorite.news_id == News.id)
            .join(NewsCategory, News.category_id == NewsCategory.id)
            .where(*self._public_favorite_filters(user_id, as_of))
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
                    raiseload = True,
                )
            )
            .order_by(NewsFavorite.created_at.desc(), NewsFavorite.id.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.scalars(statement)
        return list(result.all())