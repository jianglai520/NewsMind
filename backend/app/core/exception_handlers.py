"""将已知业务异常和请求校验错误转换为 HTTP 响应"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import (
    AuthenticationRequiredError,
    InvalidCredentialsError,
    NewsNotFoundError,
    PasswordChangeError,
    UserAlreadyExistsError,
)


def register_exception_handlers(app: FastAPI) -> None:
    """
    为应用注册已知异常处理器

    Args:
        app: 当前 FastAPI应用
    """

    @app.exception_handler(UserAlreadyExistsError)
    async def user_exists_handler(
        request: Request, exc: UserAlreadyExistsError
    ) -> JSONResponse:
        """将重复账号转换为冲突响应"""
        return JSONResponse(
            status_code=409,
            content={"code": 409, "message": "用户名已存在", "data": None},
        )

    @app.exception_handler(InvalidCredentialsError)
    async def credentials_handler(
        request: Request, exc: InvalidCredentialsError
    ) -> JSONResponse:
        """将无效登录凭据转换为未认证响应。"""
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={"code": 401, "message": "用户名或密码错误", "data": None},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        """返回不包含原始输入的参数错误。"""
        return JSONResponse(
            status_code=422,
            content={"code": 422, "message": "请求参数不符合要求", "data": None},
        )

    @app.exception_handler(AuthenticationRequiredError)
    async def authentication_handler(
        request: Request, exc: AuthenticationRequiredError
    ) -> JSONResponse:
        """统一返回访问令牌校验失败响应。"""
        return JSONResponse(
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
            content={"code": 401, "message": "请登录或重新登录", "data": None},
        )

    @app.exception_handler(PasswordChangeError)
    async def password_change_handler(
        request: Request, exc: PasswordChangeError
    ) -> JSONResponse:
        """将旧密码错误转换为固定业务响应"""
        return JSONResponse(
            status_code=400,
            content={"code": 400, "message": "旧密码错误", "data": None},
        )

    @app.exception_handler(NewsNotFoundError)
    async def news_not_found_handler(
        request: Request, exc: NewsNotFoundError
    ) -> JSONResponse:
        """对不存在和不可见新闻返回统一响应。"""
        return JSONResponse(
            status_code=404,
            content={
                "code": 404,
                "message": "新闻不存在或不可访问",
                "data": None,
            },
        )
