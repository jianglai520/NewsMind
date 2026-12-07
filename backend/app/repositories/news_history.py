"""浏览历史写入仓储，使用 MySQL 原子插入或更新时间"""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only
from sqlalchemy.sql.elements import ColumnElement

from app.models.news import News, NewsCategory
from app.models.news_history import NewsHistory
from app.repositories.news import NewsRepository


class NewsHistoryRepository:
    """使用外部会话记录最近浏览，不管理事务或新闻公开性。"""

    def __init__(self, session: AsyncSession) -> None:
        """
        初始化仓储。

        Args:
            session: 由调用者管理的请求级异步会话。
        """
        self.session = session

    async def record_view(self, *, user_id: int, news_id: int, viewed_at: datetime) -> None:
        """
        首次插入浏览记录，重复时只保留较晚的浏览时间。

        Args:
            user_id: 上层已认证用户的主键
            news_id: 上层确认公开可访问的新闻主键
            viewed_at: 上层生成的 UTC 无时区时间

        Raises:
            ValueError: 输入时间带时区，不符合数据库时间约定。
            sqlalchemy.exc.SQLAlchemyError: 数据库约束或执行错误，原样上抛
        """
        # 时间入参校验
        if viewed_at.tzinfo is not None:
            raise ValueError("浏览时间必须为 UTC 无时区时间")

        # 构造 update 语句
        statement = insert(NewsHistory.__table__).values(
            user_id = user_id,
            news_id = news_id,
            last_viewed_at = viewed_at,
        )

        # 冲突时更新（核心） -- 重复则保留较晚时间
        statement = statement.on_duplicate_key_update(
            last_viewed_at = func.greatest(NewsHistory.last_viewed_at, viewed_at)
        )

        # 只执行，不提交
        await self.session.execute(statement)

    @staticmethod
    def _public_history_filters(
            user_id: int, as_of: datetime,
    ) -> tuple[ColumnElement[bool], ...]:
        """
        组合当前用户条件和共享的新闻公开规则。

        Args:
            user_id: 上层已认证用户的主键。
            as_of: 本次查询使用的 UTC 无时区时间。

        Returns:
            计数与分页列表共同使用的过滤条件。
        """
        return (
            NewsHistory.user_id == user_id,
            *NewsRepository.public_visibility_filters(as_of),
        )

    async def count_public_history(self, *, user_id: int, as_of: datetime) -> int:
        """
        统计当前用户浏览过且仍然公开的新闻数量。

        Args:
            user_id: 上层已认证用户的主键。
            as_of: 本次查询使用的 UTC 无时区时间。

        Returns:
            可见新闻总数：没有匹配项时为0
        """
        statement = (
            select(func.count(NewsHistory.id))
            .select_from(NewsHistory)
            .join(News, NewsHistory.news_id == News.id)
            .join(NewsCategory, News.category_id == NewsCategory.id)
            .where(*self._public_history_filters(user_id, as_of))
        )
        total = await self.session.scalar(statement)
        return int(total or 0)

    async def list_public_history(self, *, user_id: int, offset: int, limit: int, as_of: datetime) ->list[tuple[News, datetime]]:
        """
        按最近浏览时间和历史主键降序分页，不读取新闻正文。

        Args:
            user_id: 上层已认证用户的主键。
            offset: 跳过的记录数，由上层计算。
            limit: 本页最大记录数，由上层校验。
            as_of: 与计数一致的 UTC 无时区时间。

        Returns:
            新闻卡片对象与最近浏览时间组成的二元组列表。
        """
        statement = (
            select(News, NewsHistory.last_viewed_at)
            .select_from(NewsHistory)
            .join(News, NewsHistory.news_id == News.id)
            .join(NewsCategory, News.category_id == NewsCategory.id)
            .where(*self._public_history_filters(user_id, as_of))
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
            .order_by(NewsHistory.last_viewed_at.desc(), NewsHistory.id.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self.session.execute(statement)
        return [(news, viewed_at) for news, viewed_at in result.all()]