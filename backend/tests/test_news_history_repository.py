"""浏览记录仓储的 MySQL SQL 编译与事务边界测试，不连接开发库"""

from collections.abc import Iterator  # 用于给 fixture 标注返回类型
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.dialects import mysql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.news_history import NewsHistoryRepository


@pytest.fixture
def history_repository() -> Iterator[SimpleNamespace]:
    """模拟执行接口，禁止预查、额外写入和仓储自行管理事务。"""
    session = AsyncMock(spec = AsyncSession)
    yield SimpleNamespace(session = session, repository = NewsHistoryRepository(session))
    for name in ("add", "flush", "commit", "rollback", "close", "scalar", "scalars", "get"):
        getattr(session, name).assert_not_called()


def test_repository_reuses_supplied_session() -> None:
    """仓储保留调用者的会话，不创建独立会话。"""
    session = AsyncMock(spec = AsyncSession)
    assert NewsHistoryRepository(session).session is session

@pytest.mark.asyncio
@pytest.mark.parametrize(("user_id", "news_id", "viewed_at"), [
    (1, 2, datetime(2026, 12, 6, 12)),
    (2, 2, datetime(2026, 12, 6, 13)),
    (1, 3, datetime(2026, 12, 5, 12)),
])
async def test_record_emits_one_upsert_with_exact_identity_and_time(
        history_repository, user_id, news_id, viewed_at
) -> None:
    """一次调用只执行一条 SQL，插入身份与时间保持输入值。"""
    context = history_repository
    assert await context.repository.record_view(
        user_id = user_id, news_id = news_id, viewed_at = viewed_at
    ) is None
    context.session.execute.assert_awaited_once()
    statement = context.session.execute.await_args.args[0]
    compiled = statement.compile(dialect = mysql.dialect())
    sql = str(compiled)
    assert sql.startswith("INSERT INTO news_histories (user_id, news_id, last_viewed_at)")
    assert compiled.params["user_id"] == user_id
    assert compiled.params["news_id"] == news_id
    assert compiled.params["last_viewed_at"] is viewed_at
    assert "ON DUPLICATE KEY UPDATE" in sql


@pytest.mark.asyncio
async def test_duplicate_updates_only_time_with_greatest(history_repository) -> None:
    """编译结果只更新时间，且使用 GREATEST 防止旧请求覆盖较新时间。"""
    context = history_repository
    viewed_at = datetime(2026, 12, 6, 12)
    await context.repository.record_view(user_id = 1, news_id = 2, viewed_at = viewed_at)
    statement = context.session.execute.await_args.args[0]
    compiled = statement.compile(dialect = mysql.dialect())
    update_sql = str(compiled).split("ON DUPLICATE KEY UPDATE", 1)[1].strip()
    assert update_sql.lower().startswith("last_viewed_at = greatest(news_histories.last_viewed_at,")
    assert "user_id =" not in update_sql
    assert "news_id =" not in update_sql
    assert "id =" not in update_sql
    assert "VALUES(" not in update_sql.upper()
    bound_times = [value for value in compiled.params.values() if isinstance(value, datetime)]
    assert len(bound_times) == 2 and all(value == viewed_at for value in bound_times)

@pytest.mark.asyncio
@pytest.mark.parametrize("rowcount", [0, 1, 2])
async def test_result_is_not_inferred_from_driver_rowcount(history_repository, rowcount) -> None:
    """MySQL 影响行数不作为浏览状态或新增判定。"""
    context = history_repository
    context.session.execute.return_value = SimpleNamespace(rowcount = rowcount)
    assert await context.repository.record_view(
        user_id = 1, news_id = 2, viewed_at = datetime(2026, 12, 6)
    ) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["integrity", "runtime"])
async def test_execute_failure_propagates(history_repository, kind) -> None:
    """外键约束与其他故障原样上抛，不伪装成成功，不自行回滚。"""
    context = history_repository
    error = (
        IntegrityError("测试语句", {}, Exception(1452, "模拟外键错误"))
        if kind == "integrity" else RuntimeError("模拟数据库故障")
    )
    context.session.execute.side_effect = error
    with pytest.raises(type(error)) as captured:
        await context.repository.record_view(
            user_id = 1, news_id = 2, viewed_at = datetime(2026, 12, 6)
        )
    assert captured.value is error

@pytest.mark.asyncio
@pytest.mark.parametrize("zone", [UTC, datetime.fromisoformat("2026-12-06T12:00:00+08:00").tzinfo])
async def test_aware_time_is_rejected_before_sql(history_repository, zone) -> None:
    """拒绝带时区时间，避免驱动隐式丢失偏移。"""
    context = history_repository
    with pytest.raises(ValueError, match = "UTC 无时区"):
        await context.repository.record_view(
            user_id = 1, news_id = 2, viewed_at = datetime(2026, 12, 6, tzinfo = zone)
        )
    context.session.execute.assert_not_called()