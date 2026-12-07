"""浏览记录业务，负责公开性检查和单次记录的事务。"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NewsNotFoundError
from app.repositories.news import NewsRepository
from app.repositories.news_history import NewsHistoryRepository
from app.schemas.news import NewsListItem
from app.schemas.news_history import NewsHistoryItem, NewsHistoryPage


class NewsHistoryService:
    """在请求独占会话中记录浏览，不与其他写业务拼接事务。"""

    def __init__(self, session: AsyncSession) -> None:
        """
        构造共享同一请求会话的两个仓储。

        Args:
            session: 当前请求独占的异步数据库会话
        """
        self.session = session
        self.repository = NewsHistoryRepository(session)
        self.news_repository = NewsRepository(session)

    async def record_view(self, *, user_id: int, news_id: int) -> None:
        """
        确认新闻公开后记录浏览，成功提交后才结束调用

        Args:
            user_id: 上层通过鉴权取得的当前用户主键
            news_id: 已通过接口参数校验的新闻主键

        Raises:
            NewsNotFoundError: 新闻不存在或不可访问
            sqlalchemy.ext.SQLAlchemyError: 查询、写入或提交失败。
        """
        viewed_at = datetime.now(UTC).replace(tzinfo = None)
        try:
            news = await self.news_repository.get_public_news_by_id(
                news_id = news_id, as_of = viewed_at
            )
            if news is None:
                raise NewsNotFoundError()
            await self.repository.record_view(
                user_id = user_id, news_id = news_id, viewed_at = viewed_at
            )
            await self.session.commit()
        except Exception:
            await self.session.rollback()
            raise

    async def list_history(self, *, user_id: int, page: int, page_size: int) -> NewsHistoryPage:
        """分页返回当前用户仍可见的历史新闻与最近浏览时间。

        Args:
            user_id: 上层鉴权取得的当前用户主键。
            page: 上层已校验的页码，从 1 开始。
            page_size: 上层已校验的每页数量。

        Returns:
            按仓储顺序排列的历史卡片、可见总数与下一页标记。

        Raises:
            sqlalchemy.exc.SQLAlchemyError: 查询失败，原样上抛。
            pydantic.ValidationError: 仓储数据不符合公开响应约定。
        """
        offset = (page - 1) * page_size
        as_of = datetime.now(UTC).replace(tzinfo = None)
        total = await self.repository.count_public_history(user_id = user_id, as_of = as_of)
        rows = await self.repository.list_public_history(
            user_id = user_id, offset = offset, limit = page_size, as_of = as_of,
        )
        items = [
            NewsHistoryItem(
                **NewsListItem.model_validate(news).model_dump(),
                last_viewed_at = viewed_at,
            )
            for news, viewed_at in rows
        ]
        return NewsHistoryPage(
            items = items, total = total, has_more = offset + len(items) < total,
        )