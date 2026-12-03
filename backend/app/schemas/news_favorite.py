"""收藏写操作的公开响应"""

from app.schemas.base import ApiSchema


class NewsFavoriteState(ApiSchema):
    """表达当前操作确认的收藏状态，不暴露用户和内部关系 ID。"""
    news_id: int
    is_favorite: bool