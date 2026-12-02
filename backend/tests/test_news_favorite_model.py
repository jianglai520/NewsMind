"""收藏模型与数据库约束的隔离测试，不连接开发 MySQL"""

from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from sqlalchemy import MetaData, Text, create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import NewsFavorite
from app.models.news import News, NewsCategory
from app.models.news_favorite import utc_now_naive
from app.models.user import User


@pytest.fixture
def favorite_session() -> Iterator[Session]:
    """创建内存表与固定样本，显式启用 SQLite 外键检查"""
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record) -> None:
        """为每个 SQLite 连接启用外键与级联删除"""
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    metadata = MetaData()
    users = User.__table__.to_metadata(metadata)
    categories = NewsCategory.__table__.to_metadata(metadata)
    news = News.__table__.to_metadata(metadata)
    news.c.content.type = Text()
    NewsFavorite.__table__.to_metadata(metadata)
    metadata.create_all(engine)
    with engine.begin() as connection:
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


def test_favorite_model_has_only_relationship_fields() -> None:
    """关系表不存在新闻副本、用户凭据或重复的收藏状态"""
    table = NewsFavorite.__table__
    assert table.name == "news_favorites"
    assert set(table.c.keys()) == {"id", "user_id", "news_id", "created_at"}
    assert all(not column.nullable for column in table.c)


def test_favorite_model_has_expected_indexes_and_foreign_keys() -> None:
    """核对分页索引、新闻反查索引和两个级联外键。"""
    table = NewsFavorite.__table__
    indexes = {index.name: tuple(column.name for column in index.columns) for index in table.indexes}
    assert indexes["ix_news_favorites_user_created_id"] == ("user_id", "created_at", "id")
    assert indexes["ix_news_favorites_news_id"] == ("news_id",)
    targets = {(fk.parent.name, fk.target_fullname, fk.ondelete) for fk in table.foreign_keys}
    assert targets == {("user_id", "users.id", "CASCADE"), ("news_id", "news.id", "CASCADE")}


def test_favorite_time_factory_uses_utc_naive() -> None:
    """默认时间生成器返回 UTC 无时区时间，而非本地墙上时间。"""
    before = datetime.now(UTC).replace(tzinfo=None)
    actual = utc_now_naive()
    after = datetime.now(UTC).replace(tzinfo=None)
    assert actual.tzinfo is None
    assert before <= actual <= after


def test_favorite_insert_fills_id_and_creation_time(favorite_session: Session) -> None:
    """插入时自动生成主键与时间，构造对象时还不会生成时间。"""
    favorite = NewsFavorite(user_id=1, news_id=1)
    assert favorite.created_at is None
    favorite_session.add(favorite)
    favorite_session.flush()
    assert isinstance(favorite.id, int)
    assert isinstance(favorite.created_at, datetime)
    assert favorite.created_at.tzinfo is None


def test_favorite_rejects_duplicate_pair(favorite_session: Session) -> None:
    """同一用户重复收藏同一新闻，由唯一约束拒绝。"""
    favorite_session.add(NewsFavorite(user_id=1, news_id=1))
    favorite_session.flush()
    with pytest.raises(IntegrityError), favorite_session.begin_nested():
        favorite_session.add(NewsFavorite(user_id=1, news_id=1))
        favorite_session.flush()
    assert favorite_session.scalar(select(func.count()).select_from(NewsFavorite)) == 1


def test_favorite_allows_different_user_or_news(favorite_session: Session) -> None:
    """用户 ID 和新闻 ID 不应分别设置为单列唯一。"""
    favorite_session.add_all([
        NewsFavorite(user_id=1, news_id=1),
        NewsFavorite(user_id=1, news_id=2),
        NewsFavorite(user_id=2, news_id=1),
    ])
    favorite_session.flush()
    assert favorite_session.scalar(select(func.count()).select_from(NewsFavorite)) == 3


@pytest.mark.parametrize(("user_id", "news_id"), [(999, 1), (1, 999)])
def test_favorite_rejects_missing_parent(favorite_session: Session, user_id: int, news_id: int) -> None:
    """外键拒绝不存在的用户或新闻。"""
    with pytest.raises(IntegrityError), favorite_session.begin_nested():
        favorite_session.add(NewsFavorite(user_id=user_id, news_id=news_id))
        favorite_session.flush()


@pytest.mark.parametrize("parent", ["user", "news"])
def test_favorite_is_removed_when_parent_is_physically_deleted(
    favorite_session: Session, parent: str
) -> None:
    """只有父记录物理删除才触发级联，不影响另一类父记录。"""
    favorite_session.add(NewsFavorite(user_id=1, news_id=1))
    favorite_session.flush()
    target = User.__table__ if parent == "user" else News.__table__
    favorite_session.execute(target.delete().where(target.c.id == 1))
    assert favorite_session.scalar(select(func.count()).select_from(NewsFavorite)) == 0
    survivor = News if parent == "user" else User
    assert favorite_session.scalar(select(func.count()).select_from(survivor)) == 2


@pytest.mark.parametrize("field", ["user_id", "news_id", "created_at"])
def test_favorite_rejects_explicit_null(favorite_session: Session, field: str) -> None:
    """数据库不允许必填字段为 NULL，包括原生 SQL 场景。"""
    values = {"user_id": 1, "news_id": 1, "created_at": datetime(2026, 12, 2)}
    values[field] = None
    with pytest.raises(IntegrityError), favorite_session.begin_nested():
        favorite_session.execute(NewsFavorite.__table__.insert().values(**values))


def test_disabling_user_does_not_physically_remove_favorite(favorite_session: Session) -> None:
    """停用用户只改变状态，不触发外键级联。鉴权由后续接口处理。"""
    favorite_session.add(NewsFavorite(user_id=1, news_id=1))
    favorite_session.flush()
    favorite_session.execute(User.__table__.update().where(User.id == 1).values(is_active=False))
    assert favorite_session.scalar(select(func.count()).select_from(NewsFavorite)) == 1














