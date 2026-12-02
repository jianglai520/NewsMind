"""读者端新闻查询接口。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_news_service
from app.schemas.base import ApiResponse
from app.schemas.news import NewsCategoryPublic, NewsDetail, NewsListPage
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


@router.get("/list", response_model=ApiResponse[NewsListPage])
async def get_news_list(
    service: NewsServiceDep,
    category_id: Annotated[int, Query(alias="categoryId", ge=1, le=2_147_483_647)],
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 10,
) -> ApiResponse[NewsListPage]:
    """
    公开查询分类新闻列表。

    Args:
        service: 当前请求的新闻服务
        category_id: 分类主键
        page: 页码
        page_size: 每页数量

    Returns:
        兼容旧前端的统一分页响应。
    """
    result = await service.list_news(
        category_id=category_id, page=page, page_size=page_size
    )
    return ApiResponse(message="获取新闻列表成功", data=result)


@router.get("/detail", response_model=ApiResponse[NewsDetail])
async def get_news_detail(
    service: NewsServiceDep,
    news_id: Annotated[int, Query(alias="id", ge=1, le=2_147_483_647)],
) -> ApiResponse[NewsDetail]:
    """
    公开读取新闻详情，不要求登录。

    Args:
        service: 当前请求的新闻服务
        news_id: 新闻主键，URL 参数名为 id

    Returns:
        统一格式的新闻详情响应
    """
    detail = await service.get_news_detail(news_id=news_id)
    return ApiResponse(message="获取新闻详情成功", data=detail)
