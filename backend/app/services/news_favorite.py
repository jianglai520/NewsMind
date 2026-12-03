"""收藏与取消收藏业务，负责事务与明确的幂等结果"""

import re
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NewsNotFoundError
from app.repositories.news import NewsRepository
from app.repositories.news_favorite import NewsFavoriteRepository
from app.schemas.news import NewsListItem, NewsListPage


def is_duplicate_favorite(error: IntegrityError) -> bool:
    """
    仅识别 MySQL 指定收藏联合唯一键的重复错误。

    Args:
        error: SQLAlchemy 包装后的完整性约束

    Returns:
        是否为 1062 且命中收藏联合唯一键：未知格式返回 False。
    """
    args = error.orig.args
    if len(args) < 2 or args[0] != 1062 or not isinstance(args[1], str):
        return False
    return re.search(
        r"for key ['`](?:[^'`]*\.)?uq_news_favorites_user_news['`]",
        args[1],
    ) is not None


class NewsFavoriteService:
    """
    在请求独占会话中管理一次收藏业务，不与其他写操作拼接。
    """

    def __init__(self, session: AsyncSession) -> None:
        """
        保留会话并构造使用同一会话的两个 Repository。

        Args:
            session: 当前请求独占的异步会话。
        """
        self.session = session
        self.repository = NewsFavoriteRepository(session)
        self.news_repository = NewsRepository(session)


    async def _require_public_news(self, *, news_id: int) -> None:
        """确认新闻满足已有公开规则，不可见时抛业务异常。"""
        as_of = datetime.now(UTC).replace(tzinfo = None)
        news = await self.news_repository.get_public_news_by_id(
            news_id = news_id, as_of = as_of
        )
        if news is None:
            raise NewsNotFoundError()

    async def add_favorite(self, *, user_id: int, news_id: int) -> bool:
        """
        公开新闻新增收藏，确认重复收藏时也返回 True

        Args:
            user_id: 上层已认证用户的主键，不接受客户端冒充。
            news_id: 已通过接口参数校验的新闻主键。

        Returns:
            True 表示本次已创建，或已确认目标收藏关系存在

        Raises:
            NewsNotFoundError: 新闻不存在或不可访问
            sqlalchemy.exc.IntegrityError: 非目标重复键或无法确认已有关系。
        """
        try:
            await self._require_public_news(news_id = news_id)
            await self.repository.create(user_id = user_id, news_id = news_id)
            await self.session.commit()
            return True
        except IntegrityError as error:
            await self.session.rollback()
            if not is_duplicate_favorite(error):
                raise
            return await self._confirm_duplicate(
                user_id = user_id, news_id = news_id, original_error = error
            )
        except Exception:
            await self.session.rollback()
            raise

    async def _confirm_duplicate(self, *, user_id: int, news_id: int, original_error: IntegrityError) -> bool:
        """回滚后重新验证公开性和关系，最后结束只读确认事务。"""
        try:
            await self._require_public_news(news_id = news_id)
            existing = await self.repository.get_by_user_and_news(
                user_id = user_id, news_id = news_id
            )
            if existing is None:
                raise original_error
            return True
        finally:
            await self.session.rollback()

    async def remove_favorite(self, *, user_id: int, news_id: int) -> bool:
        """
        取消自己的收藏，关系原本不存在时也返回未收藏状态。

        Args:
            user_id: 上层已认证用户的主键
            news_id: 已通过接口参数校验的新闻主键

        Returns:
            False 表示本次操作完成后的未收藏状态，不代表操作失败。
        """
        try:
            await self.repository.delete_by_user_and_news(
                user_id = user_id, news_id = news_id
            )
            await self.session.commit()
            return False
        except Exception:
            await self.session.rollback()
            raise

    async def get_favorite_state(self, *, user_id: int, news_id: int) -> bool:
        """
        查询当前用户对公开新闻的收藏状态

        Args:
            user_id: 已认证用户的主键
            news_id: 已通过接口参数校验的新闻主键

        Returns:
            True 表示存在当前用户的收藏关系，否则为 False

        Raises:
            NewsNotFoundError: 新闻不存在或不可访问。
        """
        await self._require_public_news(news_id = news_id)
        favorite = await self.repository.get_by_user_and_news(
            user_id = user_id, news_id = news_id
        )
        return favorite is not None

    async def list_favorites(self, *, user_id: int, page: int, page_size: int) -> NewsListPage:
        """
        分页返回当前用户仍然可见的收藏新闻。

        Args:
            user_id: 已认证用户的主键。
            page: 已校验的页码，从 1 开始。
            page_size: 已校验的每页数量。

        Returns:
            新闻卡片、可见收藏状态和是否还有下一页.
        """
        offset = (page - 1) * page_size
        as_of = datetime.now(UTC).replace(tzinfo = None)
        total = await self.repository.count_public_favorites(
            user_id = user_id, as_of = as_of
        )
        news = await self.repository.list_public_favorites(
            user_id = user_id, offset =  offset, limit = page_size, as_of = as_of
        )
        return NewsListPage(
            items = [NewsListItem.model_validate(item) for item in news],
            total = total,
            has_more = offset + len(news) < total
        )