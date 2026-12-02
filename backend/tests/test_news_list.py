"""新闻列表的公开字段、真实 SQL 查询、分页和 HTTP 测试。"""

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
from app.models.news import News, NewsCategory
from app.repositories.news import NewsRepository
from app.schemas.news import NewsListItem, NewsListPage
from app.services.news import NewsService

AS_OF = datetime(2026, 12, 1, 12, 0, 0)


def make_news(news_id: int = 1) -> News:
    """创建用于公开响应转换的未持久化新闻。"""
    return News(
        id=news_id,
        title="列表测试新闻",
        description="测试摘要",
        content="不应出现在列表中的正文",
        image_url="https://example.com/test.jpg",
        author="测试作者",
        category_id=7,
        views=5,
        status="published",
        publish_time=AS_OF,
    )


def test_news_card_fields_and_utc_contract() -> None:
    """响应沿用旧卡片字段，时间为 UTC，不暴露正文或状态。"""
    item = NewsListItem.model_validate(make_news())
    body = item.model_dump(mode="json", by_alias=True)
    assert set(body) == {
        "id",
        "title",
        "description",
        "image",
        "author",
        "categoryId",
        "views",
        "publishTime",
    }
    assert body["image"] == "https://example.com/test.jpg"
    assert item.publish_time.tzinfo is UTC
    assert body["publishTime"].endswith("Z")
    assert "不应出现在列表中的正文" not in item.model_dump_json()


def test_news_card_accepts_public_image_and_normalizes_aware_time() -> None:
    """支持公开图片字段，已带时区的时间按真实时刻转 UTC。"""
    item = NewsListItem.model_validate(
        {
            "id": 1,
            "title": "测试",
            "image": None,
            "categoryId": 7,
            "views": 0,
            "publishTime": "2026-12-01T20:00:00+08:00",
        }
    )
    assert item.image is None
    assert item.publish_time == AS_OF.replace(tzinfo=UTC)


@pytest.fixture
def sql_session() -> Iterator[Session]:
    """内存 SQLite 执行真实 SELECT，不使用开发数据库。"""
    engine = create_engine("sqlite:///:memory:")
    metadata = MetaData()
    category_table = NewsCategory.__table__.to_metadata(metadata)
    news_table = News.__table__.to_metadata(metadata)
    news_table.c.content.type = Text()
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            category_table.insert(),
            [
                {"id": 1, "name": "科技", "slug": "technology", "is_active": True},
                {"id": 2, "name": "停用", "slug": "disabled", "is_active": False},
                {"id": 3, "name": "财经", "slug": "finance", "is_active": True},
                {"id": 4, "name": "空类", "slug": "empty", "is_active": True},
            ],
        )
        rows = []
        for news_id, category_id, status, published in [
            (1, 1, "published", AS_OF - timedelta(hours=1)),
            (2, 1, "published", AS_OF - timedelta(hours=1)),
            (3, 1, "draft", AS_OF - timedelta(hours=1)),
            (4, 1, "published", AS_OF + timedelta(hours=1)),
            (5, 1, "published", None),
            (6, 2, "published", AS_OF - timedelta(hours=1)),
            (7, 1, "published", AS_OF - timedelta(hours=2)),
            (8, 1, "archived", AS_OF - timedelta(hours=1)),
            (9, 3, "published", AS_OF),
        ]:
            rows.append(
                {
                    "id": news_id,
                    "title": f"测试新闻{news_id}",
                    "content": "测试正文",
                    "category_id": category_id,
                    "status": status,
                    "publish_time": published,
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
    ("category_id", "offset", "limit", "expected_ids", "expected_total"),
    [
        (1, 0, 2, [2, 1], 3),
        (1, 2, 2, [7], 3),
        (1, 20, 2, [], 3),
        (2, 0, 10, [], 0),
        (3, 0, 10, [9], 1),
        (4, 0, 10, [], 0),
        (999, 0, 10, [], 0),
    ],
)
async def test_repository_executes_visibility_pagination_and_light_select(
    sql_session: Session,
    category_id: int,
    offset: int,
    limit: int,
    expected_ids: list[int],
    expected_total: int,
) -> None:
    """验证草稿、未来、空时间和停用分类过滤，以及排序与延迟列。"""
    session = AsyncMock(spec=AsyncSession)
    session.scalar.side_effect = sql_session.scalar
    session.scalars.side_effect = sql_session.scalars
    repository = NewsRepository(session)
    total = await repository.count_public_news(category_id=category_id, as_of=AS_OF)
    rows = await repository.list_public_news(
        category_id=category_id, offset=offset, limit=limit, as_of=AS_OF
    )
    assert total == expected_total
    assert [row.id for row in rows] == expected_ids
    for row in rows:
        assert "content" in inspect(row).unloaded
        assert "category" in inspect(row).unloaded
        assert NewsListItem.model_validate(row).id == row.id
    count_statement = session.scalar.await_args.args[0]
    list_statement = session.scalars.await_args.args[0]
    assert count_statement.whereclause.compare(list_statement.whereclause)
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["count", "list"])
async def test_news_repository_does_not_hide_database_failure(operation: str) -> None:
    """两类查询均传播数据库错误，不自行管理事务。"""
    session = AsyncMock(spec=AsyncSession)
    error = RuntimeError("模拟新闻数据库故障")
    session.scalar.side_effect = error
    session.scalars.side_effect = error
    repository = NewsRepository(session)
    with pytest.raises(RuntimeError) as captured:
        if operation == "count":
            await repository.count_public_news(category_id=1, as_of=AS_OF)
        else:
            await repository.list_public_news(
                category_id=1, offset=0, limit=10, as_of=AS_OF
            )
    assert captured.value is error
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("page", "size", "total", "length", "more"),
    [
        (1, 10, 21, 10, True),
        (2, 10, 21, 10, True),
        (3, 10, 21, 1, False),
        (4, 10, 21, 0, False),
        (1, 10, 0, 0, False),
    ],
)
async def test_news_service_pagination_and_shared_query_time(
    page: int, size: int, total: int, length: int, more: bool
) -> None:
    """计数与列表共用截止时刻，末页和超页的 hasMore 正确。"""
    service = NewsService(AsyncMock(spec=AsyncSession))
    repository = AsyncMock(spec=NewsRepository)
    repository.count_public_news.return_value = total
    repository.list_public_news.return_value = [make_news(i + 1) for i in range(length)]
    service.repository = repository
    result = await service.list_news(category_id=7, page=page, page_size=size)
    count_args = repository.count_public_news.await_args.kwargs
    list_args = repository.list_public_news.await_args.kwargs
    assert count_args["category_id"] == list_args["category_id"] == 7
    assert count_args["as_of"] is list_args["as_of"]
    assert count_args["as_of"].tzinfo is None
    assert list_args["offset"] == (page - 1) * size
    assert list_args["limit"] == size
    assert result.total == total
    assert len(result.items) == length
    assert result.has_more is more
    body = result.model_dump(mode="json", by_alias=True)
    assert set(body) == {"list", "total", "hasMore"}


@pytest.fixture
def list_api() -> Iterator[tuple[TestClient, AsyncMock]]:
    """模拟新闻服务，不连接 MySQL，不需要登录。"""
    service = AsyncMock(spec=NewsService)
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_news_service] = lambda: service
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, service


@pytest.mark.parametrize("empty", [False, True])
def test_news_list_api_preserves_legacy_contract(
    list_api: tuple[TestClient, AsyncMock], empty: bool
) -> None:
    """无需 Token，参数默认值与响应字段符合旧前端契约。"""
    client, service = list_api
    items = [] if empty else [NewsListItem.model_validate(make_news())]
    service.list_news.return_value = NewsListPage(
        items=items, total=len(items), has_more=False
    )
    response = client.get("/api/news/list", params={"categoryId": 7})
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["message"] == "获取新闻列表成功"
    assert body["data"]["total"] == len(items)
    assert body["data"]["hasMore"] is False
    assert len(body["data"]["list"]) == len(items)
    service.list_news.assert_awaited_once_with(category_id=7, page=1, page_size=10)


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"categoryId": 0},
        {"categoryId": -1},
        {"categoryId": 2147483648},
        {"categoryId": 7, "page": 0},
        {"categoryId": 7, "page": -1},
        {"categoryId": 7, "page": 10001},
        {"categoryId": 7, "pageSize": 0},
        {"categoryId": 7, "pageSize": 101},
        {"categoryId": 7, "page": "invalid"},
    ],
)
def test_news_list_api_rejects_invalid_query(
    list_api: tuple[TestClient, AsyncMock], params: dict[str, object]
) -> None:
    """非法参数返回统一 422，不进入业务方法。"""
    client, service = list_api
    response = client.get("/api/news/list", params=params)
    assert response.status_code == 422
    assert response.json() == {
        "code": 422,
        "message": "请求参数不符合要求",
        "data": None,
    }
    service.list_news.assert_not_called()


def test_news_list_api_propagates_internal_failure(
    list_api: tuple[TestClient, AsyncMock],
) -> None:
    """故障不返回 200 或泄露内部信息。"""
    client, service = list_api
    service.list_news.side_effect = RuntimeError("内部新闻故障详情")
    response = client.get("/api/news/list", params={"categoryId": 7})
    assert response.status_code == 500
    assert "内部新闻故障详情" not in response.text


def test_real_app_mounts_public_news_list_with_query_aliases() -> None:
    """真实应用挂载公开路由，并声明前端所需的查询别名。"""
    from app.main import app

    operation = app.openapi()["paths"]["/api/news/list"]["get"]
    assert not operation.get("security")
    parameters = {item["name"]: item for item in operation["parameters"]}
    assert parameters["categoryId"]["required"] is True
    assert parameters["page"]["schema"]["default"] == 1
    assert parameters["pageSize"]["schema"]["default"] == 10
