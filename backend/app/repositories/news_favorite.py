"""新闻收藏数据访问层，不管理事务提交。"""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.news_favorite import NewsFavorite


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