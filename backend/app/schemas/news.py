"""新闻业务的公开响应结构"""

from app.schemas.base import ApiSchema


class NewsCategoryPublic(ApiSchema):
    """向读者公开的新闻分类"""

    id: int
    name: str
    slug: str
