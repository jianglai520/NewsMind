"""由用户显式运行的本地 MySQL 时间防回退验证，所有测试写入均回滚。

从 NewsMind/backend 作为当前目录通过 runpy 运行。
禁止在生产库使用；暂停其他对目标历史的写入，不修改业务源码。
"""

import argparse
import asyncio
from datetime import datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import async_engine, async_session_factory
from app.models.news_history import NewsHistory
from app.repositories.news_history import NewsHistoryRepository


class VerificationFailed(Exception):
    """只携带安全的验证失败说明，不携带配置或连接信息。"""


def require(condition: bool, message: str) -> None:
    """条件不满足时终止验证。

    Args:
        condition: 当前检查是否满足预期。
        message: 不含密钥和连接信息的失败说明。
    """
    if not condition:
        raise VerificationFailed(message)


async def read_pair(
    session: AsyncSession, *, user_id: int, news_id: int, lock: bool = False,
) -> tuple[int, datetime] | None:
    """用列查询读取目标关系，避免 ORM 身份映射中的旧值。

    Args:
        session: 本次验证独占的会话。
        user_id: 已存在的测试用户主键。
        news_id: 已有浏览关系的测试新闻主键。
        lock: 是否锁定已有行，避免验证期间被其他写入改变。

    Returns:
        关系 ID 与数据库时间；没有关系时为 None。
    """
    statement = select(NewsHistory.id, NewsHistory.last_viewed_at).where(
        NewsHistory.user_id == user_id, NewsHistory.news_id == news_id,
    )
    if lock:
        statement = statement.with_for_update()
    result = await session.execute(statement)
    row = result.one_or_none()
    return None if row is None else (row[0], row[1])


async def verify(user_id: int, news_id: int) -> None:
    """验证旧时间、较新时间及迟到旧时间，最后回滚并重新核对。

    Args:
        user_id: 已存在的本地测试用户主键。
        news_id: 该用户已经浏览过的测试新闻主键。

    Raises:
        VerificationFailed: 环境或数据条件不满足，或结果不符。
    """
    url = make_url(settings.database_url)
    require(url.get_backend_name() == "mysql", "仅支持本地 MySQL。")
    require(url.host in {"127.0.0.1", "localhost", "::1"}, "拒绝连接非本机数据库。")
    # 只影响当前验证进程，避免调试日志输出查询参数。
    async_engine.echo = False
    try:
        async with async_session_factory() as session:
            try:
                engine = await session.scalar(text(
                    "SELECT ENGINE FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'news_histories'"
                ))
                require(engine is not None and engine.upper() == "INNODB", "历史表必须是 InnoDB，停止验证。")
                baseline = await read_pair(session, user_id = user_id, news_id = news_id, lock = True)
                require(baseline is not None, "目标用户和新闻没有历史；先完成上一步真实浏览测试。")
                original_id, original_time = baseline
                require(original_time.tzinfo is None, "数据库时间不符合 UTC 无时区约定。")
                older = original_time - timedelta(days = 1)
                newer = original_time + timedelta(seconds = 2)
                repository = NewsHistoryRepository(session)

                await repository.record_view(user_id = user_id, news_id = news_id, viewed_at = older)
                require(
                    await read_pair(session, user_id = user_id, news_id = news_id) == baseline,
                    "第一次旧时间写入使时间倒退或改变了原 ID。",
                )
                print("通过：旧时间不会覆盖原时间。")

                await repository.record_view(user_id = user_id, news_id = news_id, viewed_at = newer)
                expected = (original_id, newer)
                require(
                    await read_pair(session, user_id = user_id, news_id = news_id) == expected,
                    "较新时间没有更新，或改变了原 ID。",
                )
                print("通过：较新时间可以更新，原 ID 保持不变。")

                await repository.record_view(user_id = user_id, news_id = news_id, viewed_at = older)
                require(
                    await read_pair(session, user_id = user_id, news_id = news_id) == expected,
                    "迟到旧时间覆盖了较新时间。",
                )
                count = await session.scalar(select(func.count(NewsHistory.id)).where(
                    NewsHistory.user_id == user_id, NewsHistory.news_id == news_id,
                ))
                require(count == 1, "同用户同新闻出现了多条历史。")
                print("通过：迟到旧时间不覆盖较新时间，关系仍只有一行。")
            finally:
                await session.rollback()

        async with async_session_factory() as session:
            try:
                restored = await read_pair(session, user_id = user_id, news_id = news_id)
                require(restored == baseline, "回滚后数据不等于基线；请暂停其他写入并人工核对。")
            finally:
                await session.rollback()
        print("通过：独立会话确认原 ID 和原时间已恢复；本次没有提交测试写入。")
    finally:
        await async_engine.dispose()


def main() -> None:
    """校验显式运行标志和目标 ID，再启动本地回滚验证。"""
    parser = argparse.ArgumentParser(description = "仅本地 MySQL：浏览时间防回退验证，测试写入不提交。")
    parser.add_argument("--user-id", type = int, required = True)
    parser.add_argument("--news-id", type = int, required = True)
    parser.add_argument("--run-local-rollback-check", action = "store_true")
    args = parser.parse_args()
    if not args.run_local_rollback_check:
        parser.error("必须显式添加 --run-local-rollback-check；这会执行真实 SQL 后回滚。")
    if not (1 <= args.user_id <= 2_147_483_647 and 1 <= args.news_id <= 2_147_483_647):
        parser.error("用户与新闻 ID 必须是有效正整数。")
    try:
        asyncio.run(verify(args.user_id, args.news_id))
    except VerificationFailed as exc:
        print(f"验证未通过：{exc}")
        raise SystemExit(1) from None
    except (SQLAlchemyError, OSError, ValueError, TypeError, RuntimeError) as exc:
        print(f"验证发生 {type(exc).__name__}；请人工核对数据库，不要分享密钥或连接串。")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()