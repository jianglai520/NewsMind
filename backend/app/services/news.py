"""新闻查询业务。"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.news import NewsRepository
from app.schemas.news import NewsCategoryPublic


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
