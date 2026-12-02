"""读者端新闻查询接口。"""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_news_service
from app.schemas.base import ApiResponse
from app.schemas.news import NewsCategoryPublic
from app.services.news import NewsService

router = APIRouter(prefix="/api/news", tags=["新闻"])
NewsServiceDep = Annotated[NewsService, Depends(get_news_service)]


@router.get("/categories", response_model=ApiResponse[list[NewsCategoryPublic]])
async def get_news_categories(
    service: NewsServiceDep,
) -> ApiResponse[list[NewsCategoryPublic]]:
    """
    公开查询新闻分类，不要求登录。

    Args:
        service: 当前请求的新闻服务。

    Returns:
        启用分类的统一成功响应。
    """
    categories = await service.list_categories()
    return ApiResponse(message="获取新闻分类成功", data=categories)
