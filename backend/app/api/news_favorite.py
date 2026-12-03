"""新闻收藏与取消收藏的鉴权接口。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.api.deps import get_current_user, get_news_favorite_service
from app.models.user import User
from app.schemas.base import ApiResponse
from app.schemas.news import NewsListPage
from app.schemas.news_favorite import NewsFavoriteState
from app.services.news_favorite import NewsFavoriteService

router = APIRouter(prefix = "/api/news/favorites", tags = ["新闻收藏"])
CurrentUserDep = Annotated[User, Depends(get_current_user)]
FavoriteServiceDep = Annotated[NewsFavoriteService, Depends(get_news_favorite_service)]
NewsIdPath = Annotated[int, Path(ge = 1, le = 2_147_483_647)]

@router.get("/list", response_model = ApiResponse[NewsListPage])
async def get_news_favorite_list(
        user: CurrentUserDep,
        service: FavoriteServiceDep,
        page: Annotated[int, Query(ge = 1, le = 10_000)] = 1,
        page_size: Annotated[int, Query(alias = "pageSize", ge = 1, le = 100)] = 10,
) -> ApiResponse[NewsListPage]:
    """
    分页读取当前用户收藏的公开新闻。

    Args:
        user: 鉴权依赖查询的当前有效用户。
        service: 当前请求的收藏业务服务。
        page: 从 1 开始的页码。
        page_size: 每页数量，公开参数名为 pageSize。

    Returns:
        使用 list、total、hasMore 字段的统一分页响应。
    """
    user_id = user.id
    result = await service.list_favorites(
        user_id = user_id, page = page, page_size = page_size
    )
    return ApiResponse(message = "获取收藏列表成功", data = result)



@router.put("/{news_id}", response_model = ApiResponse[NewsFavoriteState])
async def add_news_favorite(
        news_id: NewsIdPath, user: CurrentUserDep, service: FavoriteServiceDep
) -> ApiResponse[NewsFavoriteState]:
    """
    收藏公开新闻，重复收藏保持已收藏

    Args:
        news_id: URL 中的新闻主键。
        user: 鉴权依赖查询的当前有效用户。
        service: 当前请求的收藏业务服务。

    Returns:
        包含新闻主键和已确认收藏状态的统一响应，
    """
    user_id = user.id
    is_favorite = await service.add_favorite(user_id = user_id, news_id = news_id)
    return ApiResponse(
        message = "收藏成功",
        data = NewsFavoriteState(news_id = news_id, is_favorite = is_favorite),
    )

@router.delete("/{news_id}", response_model = ApiResponse[NewsFavoriteState])
async def remove_news_favorite(
        news_id: NewsIdPath, user: CurrentUserDep, service: FavoriteServiceDep
) -> ApiResponse[NewsFavoriteState]:
    """
    取消当前用户的收藏，原本不存在也返回未收藏状态。

    Args:
        news_id: URL 中的新闻主键。
        user: 鉴权依赖查询的当前有效用户。
        service: 当前请求的收藏业务服务。

    Returns:
        操作完成后的未收藏状态，不以布尔值判断成功或失败。
    """
    user_id = user.id
    is_favorite = await service.remove_favorite(user_id = user_id, news_id = news_id)
    return ApiResponse(
        message = "取消收藏成功",
        data = NewsFavoriteState(news_id = news_id, is_favorite = is_favorite)
    )

@router.get("/{news_id}", response_model = ApiResponse[NewsFavoriteState])
async def get_news_favorite_state(
        news_id: NewsIdPath, user: CurrentUserDep, service: FavoriteServiceDep
) -> ApiResponse[NewsFavoriteState]:
    """
    返回当前用户对公开新闻的收藏状态

    Args:
        news_id: URL 中的新闻主键
        user: 鉴权依赖查询的当前有效用户
        service: 当前请求的收藏业务服务。

    Returns:
        包含新闻主键和收藏状态的统一响应。
    """
    user_id = user.id
    is_favorite = await service.get_favorite_state(
        user_id = user_id, news_id = news_id
    )
    return ApiResponse(
        message = "查询成功",
        data = NewsFavoriteState(news_id = news_id, is_favorite = is_favorite)
    )