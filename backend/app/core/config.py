"""应用配置模块"""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 路径基准（项目根目录）
BASE_DIR = (
    Path(__file__).resolve().parents[2]
)  # 当前文件的路径转成绝对路径并解析软连接；parents[2]向上跳两级目录


# Settings类
# BaseSettings 让字段按优先级自动从多个来源获取，并做类型转换与校验
class Settings(BaseSettings):
    """NewsMind 应用配置。"""

    app_name: str = "NewsMind API"
    app_env: str = "development"
    debug: bool = False
    database_url: str  # 无默认值，必填（缺了应用启动直接失败）
    jwt_secret_key: str   # 签名密钥（用来对 JWT 做 HMAC 签名
    jwt_algorithm: str = "HS256"  # 签名算法（对称加密）
    access_token_expire_minutes: int = 60 * 24 # 过期时间--也就是一天（1440分钟）

    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",  # 指定 .env 路径（前面用 BASE_DIR拼，保证稳定）
        env_file_encoding="utf-8",  # 显式编码
        extra="ignore",  # .env有多余变量不报错
    )


# 缓存单例
@lru_cache
# @lru_cache 的作用是 第一次调用真正构造 Settings()，之后直接返回缓存对象
def get_settings() -> Settings:
    """
    获取应用配置单例。

    Returns:
        解析后的应用配置。
    """
    return Settings()


settings = get_settings()
