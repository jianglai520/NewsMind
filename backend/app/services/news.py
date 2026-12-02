"""新闻查询业务。"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NewsNotFoundError
from app.repositories.news import NewsRepository
from app.schemas.news import NewsCategoryPublic, NewsDetail, NewsListItem, NewsListPage


class NewsService:
    """组织新闻业务查询并构造公开数据。"""

    def __init__(self, session: AsyncSession) -> None:
        """
        初始化新闻服务。

        Args:
            session: 当前请求的数据库会话。
        """
        self.repository = NewsRepository(session)

    async def list_categories(self) -> list[NewsCategoryPublic]:
        """
        返回启用分类的公开信息。

        Returns:
            可序列化的分类响应列表。
        """
        categories = await self.repository.list_active_categories()
        return [NewsCategoryPublic.model_validate(item) for item in categories]

    async def list_news(
        self, *, category_id: int, page: int, page_size: int
    ) -> NewsListPage:
        """
        查询已校验分页参数对应的新闻卡片

        Args:
            category_id: 分类主键
            page: 从 1 开始的页码
            page_size: 每页最大数量

        Returns:
            新闻卡片、总数与是否还有下一页
        """
        offset = (page - 1) * page_size
        as_of = datetime.now(UTC).replace(tzinfo=None)
        total = await self.repository.count_public_news(
            category_id=category_id, as_of=as_of
        )
        news = await self.repository.list_public_news(
            category_id=category_id, offset=offset, limit=page_size, as_of=as_of
        )
        return NewsListPage(
            items=[NewsListItem.model_validate(item) for item in news],
            total=total,
            has_more=offset + len(news) < total,
        )

    async def get_news_detail(self, *, news_id: int) -> NewsDetail:
        """
        查询可见新闻并构造公开详情

        Args:
            news_id: 已通过接口校验的新闻主键

        Returns:
            包含正文与来源信息的公开详情。

        Raises:
            NewsNotFoundError: 新闻不存在或不可访问。
        """
        as_of = datetime.now(UTC).replace(tzinfo=None)
        news = await self.repository.get_public_news_by_id(news_id=news_id, as_of=as_of)
        if news is None:
            raise NewsNotFoundError()
        return NewsDetail.model_validate(news)
