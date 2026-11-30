"""用户 Schema 的输入约束与响应隔离测试"""

"""
datetime, UTC: 用来构造一个真实的时间对象，模拟数据库里的用户记录
SimpleNamespace: Python标准库里的轻量对象，可以随便挂属性 -- 本文件用来伪造一条数据库用户记录。避免真的连数据库
pytest: 测试框架,提供 raises、parametrize 等工具
ValidationError: Pydantic 校验失败后抛出的异常
"""
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.base import ApiResponse
from app.schemas.user import UserAuthData, UserLogin, UserPublic, UserRegister


# 验证向后兼容性
def test_register_accepts_legacy_frontend_payload() -> None:
    """旧前端只传账号和密码时仍然可以注册。"""
    request = UserRegister(username="reader_01", password="demo-123")
    assert request.nickname is None
    assert "demo-123" not in repr(request)


# 拒绝非法注册输入（参数化测试）
# 用同一段逻辑跑 4 组坏数据，验证注册 Schema 的输入约束。
@pytest.mark.parametrize(
    "payload",
    [
        {"username": "ab", "password": "demo-123"},
        {"username": "reader_01", "password": "short"},
        {"username": "reader_01", "password": "x" * 129},
        {"username": "reader_01", "password": "demo-123", "isActive": True},
    ],
)
def test_register_reject_invalid_payload(payload: dict[str, object]) -> None:
    """拒绝非法账号、密码和额外权限字段"""
    with pytest.raises(ValidationError):
        # model_validate()方法：接收一个“原始输入”，按 UserRegister 定义的字段和校验规则去校验并转换，成功则返回一个 UserRegister实例，失败则抛出 ValidationError
        UserRegister.model_validate(payload)


def test_password_whitespace_is_preserved() -> None:
    """密码收尾空格属于密码本身"""
    request = UserRegister(username="reader_01", password=" demo-123 ")
    assert request.password == " demo-123 "


def test_login_accepts_nonempty_password() -> None:
    """登录不重复执行注册密码长度规则"""
    assert UserLogin(username="reader_01", password="short").password == "short"


def test_public_response_excludes_secrets_and_uses_aliases() -> None:
    """公开响应过滤密码字段，并兼容前端的驼峰命名"""
    user = SimpleNamespace(
        id=1,
        username="reader_01",
        nickname="新闻读者",
        avatar=None,
        bio=None,
        created_at=datetime.now(UTC),
        password_hash="TEST_ONLY_HASH",
    )
    public_user = UserPublic.model_validate(user)
    response = ApiResponse[UserAuthData](
        data=UserAuthData(token="TEST_ONLY_TOKEN", user_info=public_user)
    )
    body = response.model_dump(mode="json", by_alias=True)
    assert body["code"] == 200
    assert body["data"]["token"] == "TEST_ONLY_TOKEN"
    info = body["data"]["userInfo"]
    assert "createdAt" in info
    assert "created_at" not in info
    assert "password" not in info
    assert "password_hash" not in info
    assert "passwordHash" not in info
    assert "TEST_ONLY_HASH" not in response.model_dump_json(by_alias=True)
