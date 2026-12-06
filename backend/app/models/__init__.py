"""集中导出全部 ORM 模型"""

# 把散落在各个模块中的ORM模型集中导入并统一对外暴露

from app.models.base import Base, TimestampMixin  # 导入声明式基类、混入类（Mixin）

# 导入具体业务模型
from app.models.news import News, NewsCategory
from app.models.news_favorite import NewsFavorite
from app.models.news_history import NewsHistory
from app.models.user import User

__all__ = [
    "Base", "News", "NewsCategory", "NewsFavorite",
     "NewsHistory", "TimestampMixin",  "User"]
