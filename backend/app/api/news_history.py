"""当前用户显式记录新闻浏览的鉴权接口。"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from app.api.deps import get_current_user, get_news_history_service
from app.models.user import User
from app.schemas.base import ApiResponse
from app.schemas.news_history import NewsHistoryPage
from app.services.news_history import NewsHistoryService

router = APIRouter(prefix = "/api/news/history", tags = ["浏览历史"])
CurrentUserDep = Annotated[User, Depends(get_current_user)]
HistoryServiceDep = Annotated[NewsHistoryService, Depends(get_news_history_service)]
NewsIdPath = Annotated[int, Path(ge = 1, le = 2_147_483_647)]

@router.get("/list", response_model = ApiResponse[NewsHistoryPage])
async def get_news_history_list(
        user: CurrentUserDep,
        service: HistoryServiceDep,
        page: Annotated[int, Query(ge = 1, le = 10_000)] = 1,
        page_size: Annotated[int, Query(alias = "pageSize", ge = 1, le = 100)] = 10,
) -> ApiResponse[NewsHistoryPage]:
    """
    分页读取当前用户仍可见的历史，不更新最新浏览时间。

    Args:
        user: 鉴权依赖取得的当前有效用户。
        service: 当前请求的浏览历史服务。
        page: 从 1 开始的页码。
        page_size: 每页数量，公开参数名为 pageSize。

    Returns:
        含历史卡片、可见总数和下一页标记的统一响应。
    """
    user_id = user.id
    result = await service.list_history(user_id = user_id, page = page, page_size = page_size)
    return ApiResponse(message = "获取浏览历史成功", data = result)

@router.post("/{news_id}", response_model = ApiResponse[None])
async def record_news_view(
        news_id: NewsIdPath, user: CurrentUserDep, service: HistoryServiceDep,
) -> ApiResponse[None]:
    """
    在业务提交成功后返回确认，不返回浏览时间或内部关系 ID。

    Args:
        news_id: URL 中的新闻主键
        user: 已通过鉴权的当前有效用户
        service: 当前请求的浏览历史业务服务

    Returns:
        data 为 null 的同一成功响应。
    """
    user_id = user.id
    await service.record_view(user_id=user_id, news_id=news_id)
    return ApiResponse[None](message = "记录浏览成功", data = None)