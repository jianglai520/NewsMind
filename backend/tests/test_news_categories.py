"""新闻分类响应、查询和 HTTP 接口的隔离测试。"""

from collections.abc import Iterator
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_news_service
from app.api.news import router
from app.core.exception_handlers import register_exception_handlers
from app.models.news import NewsCategory
from app.repositories.news import NewsRepository
from app.schemas.news import NewsCategoryPublic
from app.services.news import NewsService


def make_category() -> NewsCategory:
    """创建未入库的分类对象，仅供测试公开字段转换。"""
    return NewsCategory(
        id=7, name="科技", slug="technology", sort_order=7, is_active=True
    )


def test_category_schema_exclude_internal_fields() -> None:
    """从 ORM 转换时只输出约定字段，不访问关联新闻。"""
    category = make_category()
    assert "news_list" not in category.__dict__
    data = NewsCategoryPublic.model_validate(category)
    assert data.model_dump(by_alias=True) == {
        "id": 7,
        "name": "科技",
        "slug": "technology",
    }
    assert "news_list" not in category.__dict__


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [False, True])
async def test_category_repository_filters_orders_and_does_not_commit(
    empty: bool,
) -> None:
    """SQL 过滤启用分类并稳定排序，只读查询不提交。"""
    session = AsyncMock(spec=AsyncSession)
    expected = [] if empty else [make_category()]
    session.scalars.return_value = Mock(all=Mock(return_value=expected))

    result = await NewsRepository(session).list_active_categories()

    assert result == expected
    session.scalars.assert_awaited_once()
    statement = session.scalars.await_args.args[0]
    assert statement.column_descriptions[0]["entity"] is NewsCategory
    assert statement.whereclause.compare(NewsCategory.is_active.is_(True))
    sql = " ".join(str(statement).split())
    assert sql.endswith(
        "ORDER BY news_categories.sort_order ASC, news_categories.id ASC"
    )
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_category_repository_propagates_database_failure() -> None:
    """数据库故障必须向上传播，不能伪造空结果"""
    session = AsyncMock(spec=AsyncSession)
    error = RuntimeError("分类数据库故障")
    session.scalars.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await NewsRepository(session).list_active_categories()
    assert captured.value is error
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("empty", [False, True])
async def test_category_service_builds_public_response(empty: bool) -> None:
    """服务返回公开 Schema，空查询结果仍为空列表。"""
    service = NewsService(AsyncMock(spec=AsyncSession))
    repository = AsyncMock(spec=NewsRepository)
    repository.list_active_categories.return_value = [] if empty else [make_category()]
    service.repository = repository

    result = await service.list_categories()

    repository.list_active_categories.assert_awaited_once_with()
    if empty:
        assert result == []
    else:
        assert len(result) == 1
        assert isinstance(result[0], NewsCategoryPublic)
        assert result[0].slug == "technology"


@pytest.fixture
def category_api() -> Iterator[tuple[TestClient, AsyncMock]]:
    """替换新闻服务，接口不连接真实数据库"""
    service = AsyncMock(spec=NewsService)
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_news_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, service


@pytest.mark.parametrize("empty", [False, True])
def test_category_api_is_public_and_preserves_array_contract(
    category_api: tuple[TestClient, AsyncMock], empty: bool
) -> None:
    """不带 Token 可访问；data 是数组，空列表也返回200。"""
    client, service = category_api
    expected = [] if empty else [{"id": 7, "name": "科技", "slug": "technology"}]
    service.list_categories.return_value = [
        NewsCategoryPublic.model_validate(item) for item in expected
    ]

    response = client.get("/api/news/categories")

    assert response.status_code == 200
    assert response.json() == {
        "code": 200,
        "message": "获取新闻分类成功",
        "data": expected,
    }
    service.list_categories.assert_awaited_once_with()


def test_category_api_does_not_hide_internal_failure(
    category_api: tuple[TestClient, AsyncMock],
) -> None:
    """内部故障返回 500， 不是成功响应或空数组。"""
    client, service = category_api
    service.list_categories.side_effect = RuntimeError("分类内部故障详情")
    response = client.get("/api/news/categories")
    assert response.status_code == 500
    assert "分类内部故障详情" not in response.text


def test_real_app_mounts_public_category_route() -> None:
    """真实应用挂载分类路由，且不声明 Bearer 认证"""
    from app.main import app

    operation = app.openapi()["paths"]["/api/news/categories"]["get"]
    assert not operation.get("security")