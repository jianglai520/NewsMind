"""新闻详情的公开响应、可见性查询与 HTTP 测试。"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, Text, create_engine, inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.api.deps import get_news_service
from app.api.news import router
from app.core.exception_handlers import register_exception_handlers
from app.core.exceptions import NewsNotFoundError
from app.models.news import News, NewsCategory
from app.repositories.news import NewsRepository
from app.schemas.news import NewsDetail
from app.services.news import NewsService

AS_OF = datetime(2026, 12, 1, 12, 0)


def make_detail_news() -> News:
    """构造未入库新闻，供响应和服务隔离测试使用。"""
    return News(
        id=1,
        title="详情测试新闻",
        description="测试摘要",
        content="第一段\n\n第二段",
        image_url="https://example.com/detail.jpg",
        author="测试作者",
        category_id=1,
        views=8,
        publish_time=AS_OF,
        status="published",
        source_name="测试来源",
        source_url="https://example.com/news/1",
    )


def test_detail_schema_expose_only_public_fields() -> None:
    """详情包含正文与来源，继承图片别名和 UTC 时间转换。"""
    news = make_detail_news()
    detail = NewsDetail.model_validate(news)
    body = detail.model_dump(mode="json", by_alias=True)
    assert set(body) == {
        "id",
        "title",
        "description",
        "image",
        "author",
        "categoryId",
        "views",
        "publishTime",
        "content",
        "sourceName",
        "sourceUrl",
    }
    assert body["content"] == "第一段\n\n第二段"
    assert body["image"] == "https://example.com/detail.jpg"
    assert body["sourceName"] == "测试来源"
    assert body["sourceUrl"] == "https://example.com/news/1"
    assert detail.publish_time.tzinfo is UTC
    assert body["publishTime"].endswith("Z")
    assert "category" not in news.__dict__


@pytest.fixture
def detail_sql_session() -> Iterator[Session]:
    """在内存 SQLite 中建立隔离数据，不连接开发 MySQL。"""
    engine = create_engine("sqlite:///:memory:")
    metadata = MetaData()
    categories = NewsCategory.__table__.to_metadata(metadata)
    news_table = News.__table__.to_metadata(metadata)
    news_table.c.content.type = Text()
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            categories.insert(),
            [
                {"id": 1, "name": "启用", "slug": "active", "is_active": True},
                {"id": 2, "name": "停用", "slug": "inactive", "is_active": False},
            ],
        )
        rows = []
        for news_id, category_id, status, published in [
            (1, 1, "published", AS_OF - timedelta(hours=1)),
            (2, 1, "published", AS_OF),
            (3, 1, "draft", AS_OF - timedelta(hours=1)),
            (4, 1, "published", AS_OF + timedelta(hours=1)),
            (5, 1, "published", None),
            (6, 2, "published", AS_OF - timedelta(hours=1)),
            (7, 1, "archived", AS_OF - timedelta(hours=1)),
        ]:
            rows.append(
                {
                    "id": news_id,
                    "category_id": category_id,
                    "status": status,
                    "publish_time": published,
                    "title": f"测试新闻{news_id}",
                    "content": "测试正文",
                    "views": 8,
                    "source_name": "测试来源",
                    "source_url": "https://example.com/test",
                }
            )
        connection.execute(news_table.insert(), rows)
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("news_id", "visible"),
    [
        (1, True),
        (2, True),
        (3, False),
        (4, False),
        (5, False),
        (6, False),
        (7, False),
        (999, False),
    ],
)
async def test_detail_repository_executes_visibility_rules(
    detail_sql_session: Session, news_id: int, visible: bool
) -> None:
    """按 ID 查询也必须过滤草稿、未来、空时间和停用分类。"""
    session = AsyncMock(spec=AsyncSession)
    session.scalar.side_effect = detail_sql_session.scalar
    result = await NewsRepository(session).get_public_news_by_id(
        news_id=news_id, as_of=AS_OF
    )
    assert (result is not None) is visible
    if visible:
        assert result.id == news_id
        assert result.content == "测试正文"
        assert result.views == 8
        assert "category" in inspect(result).unloaded
        assert NewsDetail.model_validate(result).source_name == "测试来源"
    session.scalar.assert_awaited_once()
    session.execute.assert_not_called()
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
async def test_detail_loads_body_after_light_list_in_same_session(
    detail_sql_session: Session,
) -> None:
    """同一会话先查轻量列表后查详情，仍可读取完整正文。"""
    session = AsyncMock(spec=AsyncSession)
    session.scalar.side_effect = detail_sql_session.scalar
    session.scalars.side_effect = detail_sql_session.scalars
    repository = NewsRepository(session)
    items = await repository.list_public_news(
        category_id=1, offset=0, limit=10, as_of=AS_OF
    )
    first = next(item for item in items if item.id == 1)
    assert "content" in inspect(first).unloaded
    detail = await repository.get_public_news_by_id(news_id=1, as_of=AS_OF)
    assert detail is first
    assert "content" not in inspect(detail).unloaded
    assert NewsDetail.model_validate(detail).content == "测试正文"


@pytest.mark.asyncio
async def test_detail_repository_propagates_database_failure() -> None:
    """数据库异常不转换为空对象，不擅自提交事务。"""
    session = AsyncMock(spec=AsyncSession)
    error = RuntimeError("模拟详情数据库故障")
    session.scalar.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await NewsRepository(session).get_public_news_by_id(news_id=1, as_of=AS_OF)
    assert captured.value is error
    session.commit.assert_not_called()


@pytest.mark.asyncio
async def test_detail_service_returns_public_data_without_writing() -> None:
    """服务将 ORM 转为详情响应，时间参数保持 UTC 无时区。"""
    session = AsyncMock(spec=AsyncSession)
    service = NewsService(session)
    repository = AsyncMock(spec=NewsRepository)
    repository.get_public_news_by_id.return_value = make_detail_news()
    service.repository = repository
    result = await service.get_news_detail(news_id=1)
    assert isinstance(result, NewsDetail)
    assert result.views == 8
    repository.get_public_news_by_id.assert_awaited_once()
    args = repository.get_public_news_by_id.await_args.kwargs
    assert args["news_id"] == 1
    assert args["as_of"].tzinfo is None
    session.commit.assert_not_called()
    session.execute.assert_not_called()


@pytest.mark.asyncio
async def test_detail_service_rejects_unavailable_news() -> None:
    """不可见或不存在统一抛业务异常。"""
    service = NewsService(AsyncMock(spec=AsyncSession))
    service.repository = AsyncMock(spec=NewsRepository)
    service.repository.get_public_news_by_id.return_value = None
    with pytest.raises(NewsNotFoundError):
        await service.get_news_detail(news_id=999)


@pytest.mark.asyncio
async def test_detail_service_does_not_convert_failure_to_not_found() -> None:
    """故障不是新闻不存在，保留原异常。"""
    service = NewsService(AsyncMock(spec=AsyncSession))
    service.repository = AsyncMock(spec=NewsRepository)
    error = RuntimeError("模拟详情查询故障")
    service.repository.get_public_news_by_id.side_effect = error
    with pytest.raises(RuntimeError) as captured:
        await service.get_news_detail(news_id=1)
    assert captured.value is error


@pytest.fixture
def detail_api() -> Iterator[tuple[TestClient, AsyncMock]]:
    """模拟新闻服务，保留真实路由、响应模型和异常处理器。"""
    service = AsyncMock(spec=NewsService)
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_news_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, service


def test_detail_api_is_public_and_preserves_field_contract(
    detail_api: tuple[TestClient, AsyncMock],
) -> None:
    """不携带 Token 可读，详情字段兼容旧页面。"""
    client, service = detail_api
    service.get_news_detail.return_value = NewsDetail.model_validate(make_detail_news())
    response = client.get("/api/news/detail", params={"id": 1})
    assert response.status_code == 200
    assert response.json()["code"] == 200
    assert response.json()["message"] == "获取新闻详情成功"
    body = response.json()["data"]
    assert body["id"] == 1
    assert body["content"] == "第一段\n\n第二段"
    assert body["image"] == "https://example.com/detail.jpg"
    assert body["publishTime"].endswith("Z")
    assert "status" not in body
    service.get_news_detail.assert_awaited_once_with(news_id=1)


@pytest.mark.parametrize(
    "params", [{}, {"id": 0}, {"id": -1}, {"id": 2147483648}, {"id": "abc"}]
)
def test_detail_api_rejects_invalid_id(
    detail_api: tuple[TestClient, AsyncMock], params: dict[str, object]
) -> None:
    """非法 ID 返回 422，不进入业务方法。"""
    client, service = detail_api
    response = client.get("/api/news/detail", params=params)
    assert response.status_code == 422
    assert response.json() == {
        "code": 422,
        "message": "请求参数不符合要求",
        "data": None,
    }
    service.get_news_detail.assert_not_called()


def test_detail_api_maps_unavailable_to_fixed_404(
    detail_api: tuple[TestClient, AsyncMock],
) -> None:
    """404 不回显业务异常中可能出现的内部信息。"""
    client, service = detail_api
    service.get_news_detail.side_effect = NewsNotFoundError("隐藏新闻标题与正文")
    response = client.get("/api/news/detail", params={"id": 3})
    assert response.status_code == 404
    assert response.json() == {
        "code": 404,
        "message": "新闻不存在或不可访问",
        "data": None,
    }
    assert "隐藏新闻" not in response.text


def test_detail_api_does_not_hide_internal_failure(
    detail_api: tuple[TestClient, AsyncMock],
) -> None:
    """内部故障返回 500，不伪装为 404 或泄露详情。"""
    client, service = detail_api
    service.get_news_detail.side_effect = RuntimeError("内部详情故障信息")
    response = client.get("/api/news/detail", params={"id": 1})
    assert response.status_code == 500
    assert "内部详情故障信息" not in response.text


def test_real_app_mounts_public_detail_route() -> None:
    """真实应用挂载公开详情，ID 查询参数名保持兼容。"""
    from app.main import app

    operation = app.openapi()["paths"]["/api/news/detail"]["get"]
    assert not operation.get("security")
    parameter = next(item for item in operation["parameters"] if item["name"] == "id")
    assert parameter["required"] is True
    assert parameter["schema"]["minimum"] == 1
