"""新闻与分类数据访问层"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.news import NewsCategory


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
