"""与 HTTP 协议无关的业务异常。"""


class UserAlreadyExistsError(Exception):
    """用户名已被注册。"""


class InvalidCredentialsError(Exception):
    """账号或密码无效，或账号不可用。"""


class AuthenticationRequiredError(Exception):
    """访问令牌缺失、无效或对用户不可用。"""


class PasswordChangeError(Exception):
    """修改密码时，旧密码验证失败。"""


class NewsNotFoundError(Exception):
    """读者请求的新闻不存在或不可公开访问。"""
