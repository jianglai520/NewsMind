"""浏览记录模型与数据库约束的隔离测试，不连接开发 MySQL"""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import MetaData, Text, create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import NewsHistory
from app.models.news import News, NewsCategory
from app.models.news_history import utc_now_naive
from app.models.user import User


@pytest.fixture
def history_session() -> Iterator[Session]:
    """创建内存表与固定样本，显式启用 SQLite 外键检查"""
    engine = create_engine("sqlite:///:memory:")   # 创建一个 SQLite 内存数据库引擎（隔离测试 -- 不连开发 MySQL）

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record) -> None:
        """为每个 SQLite 连接启用外键与级联删除"""
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    metadata = MetaData()  # 新建一个空的元数据容器
    users = User.__table__.to_metadata(metadata)  # to_metadata -- 复制
    categories = NewsCategory.__table__.to_metadata(metadata)
    news = News.__table__.to_metadata(metadata)
    news.c.content.type = Text()
    NewsHistory.__table__.to_metadata(metadata)
    metadata.create_all(engine)
    with engine.begin() as connection:   # 开一个事务（begin() 会自动 commit / 出错 rollback），拿到一个 Core 连接 connection。
        connection.execute(users.insert(), [
            {"id": number, "username": f"test-{number}",
             "nickname": "隔离测试用户", "password_hash": "test-only-placeholder"}
            for number in (1, 2)
        ])
        connection.execute(categories.insert(), {"id": 1, "name": "测试", "slug": "test"})
        connection.execute(news.insert(), [
            {"id": number, "title": f"测试新闻{number}", "content": "测试正文", "category_id": 1}
            for number in (1, 2)
        ])
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()

def test_history_model_has_only_relationship_fields() -> None:
    """关系表不存在新闻副本、用户凭据或重复的浏览记录状态"""
    table = NewsHistory.__table__
    assert table.name == "news_histories"
    assert set(table.c.keys()) == {"id", "user_id", "news_id", "last_viewed_at"}
    assert all(not column.nullable for column in table.c)

def test_history_model_has_expected_indexes_and_foreign_keys() -> None:
    """核对分页索引、新闻反差索引和两个级联外外键。"""
    table = NewsHistory.__table__
    indexes = {index.name: tuple(column.name for column in index.columns) for index in table.indexes}
    assert indexes["ix_news_histories_user_viewed_id"] == ("user_id", "last_viewed_at", "id")
    assert indexes["ix_news_histories_news_id"] == ("news_id",)
    targets = {(fk.parent.name, fk.target_fullname, fk.ondelete) for fk in table.foreign_keys}
    assert targets == {("user_id", "users.id", "CASCADE"), ("news_id", "news.id", "CASCADE")}


def test_history_time_factory_uses_utc_naive() -> None:
    """默认时间生成器返回 UTC 无时区时间，而非本地墙上时间"""
    before = datetime.now(UTC).replace(tzinfo = None)
    actual = utc_now_naive()
    after = datetime.now(UTC).replace(tzinfo = None)
    assert actual.tzinfo is None
    assert before <= actual <= after

def test_history_insert_fills_id_and_creation_time(history_session: Session) -> None:
    """插入时自动生成主键与时间， 构造对象时还不会生成时间。"""
    history = NewsHistory(user_id = 1, news_id = 1)
    assert history.last_viewed_at is None
    history_session.add(history)
    history_session.flush()
    assert isinstance(history.id, int)
    assert isinstance(history.last_viewed_at, datetime)
    assert history.last_viewed_at.tzinfo is None

def test_history_rejects_duplicate_pair(history_session: Session) -> None:
    """重复插入相同关系必然失败，后续由仓储处理重复浏览"""
    history_session.add(NewsHistory(user_id = 1, news_id = 1))
    history_session.flush()
    with pytest.raises(IntegrityError), history_session.begin_nested():
        history_session.add(NewsHistory(user_id = 1, news_id = 1))
        history_session.flush()
    assert history_session.scalar(select(func.count()).select_from(NewsHistory)) == 1

def test_history_allows_different_user_or_news(history_session: Session) -> None:
    """允许同一用户浏览不同新闻，也允许不同用户浏览同一新闻。"""
    history_session.add_all([
        NewsHistory(user_id = 1, news_id = 1),
        NewsHistory(user_id = 1, news_id = 2),
        NewsHistory(user_id = 2, news_id = 1),
    ])
    history_session.flush()
    assert history_session.scalar(select(func.count()).select_from (NewsHistory)) == 3


@pytest.mark.parametrize(("user_id", "news_id"), [(999, 1), (1, 999)])
def test_history_rejects_missing_parent(history_session: Session, user_id: int, news_id: int) -> None:
    """外键拒绝不存在的用户或新闻"""
    with pytest.raises(IntegrityError), history_session.begin_nested():
        history_session.add(NewsHistory(user_id = user_id, news_id = news_id))
        history_session.flush()

@pytest.mark.parametrize("parent", ["user", "news"])
def test_history_is_removed_when_parent_is_physically_deleted(
        history_session: Session, parent: str
) -> None:
    """只有父记录物理删除才触发级联，不影响另一类父记录"""
    history_session.add(NewsHistory(user_id = 1, news_id = 1))
    history_session.flush()
    target = User.__table__ if parent == "user" else News.__table__
    history_session.execute(target.delete().where(target.c.id == 1))
    assert history_session.scalar(select(func.count()).select_from(NewsHistory)) == 0
    survivor = News if parent == "user" else User
    assert history_session.scalar(select(func.count()).select_from(survivor)) == 2

@pytest.mark.parametrize("field", ["user_id", "news_id", "last_viewed_at"])
def test_history_rejects_explicit_null(history_session: Session, field: str) -> None:
    """数据库不允许必填字段为 NULL，包括原生 SQL 场景"""
    values = {"user_id": 1, "news_id": 1, "last_viewed_at": datetime(2026, 12, 2)}
    values[field] = None
    with pytest.raises(IntegrityError), history_session.begin_nested():
        history_session.execute(NewsHistory.__table__.insert().values(**values))

def test_disabling_user_does_not_physically_remove_history(history_session: Session) -> None:
    """停用用户只改变状态，不触发外键级联。鉴权由后续接口处理。"""
    history_session.add(NewsHistory(user_id = 1, news_id = 1))
    history_session.flush()
    history_session.execute(User.__table__.update().where(User.id == 1).values(is_active = False))
    assert history_session.scalar(select(func.count()).select_from(NewsHistory)) == 1

def test_history_time_does_not_auto_update_or_use_server_default() -> None:
    """插入默认值不等于重复浏览更新时间，也不适用数据库本地时间。"""
    column = NewsHistory.__table__.c.last_viewed_at
    assert column.default is not None and column.default.is_callable
    assert column.server_default is None
    assert column.onupdate is None
    assert column.server_onupdate is None