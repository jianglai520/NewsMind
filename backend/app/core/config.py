"""应用配置模块"""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    """NewsMind 应用配置。"""
    app_name: str = "NewsMind API"
    app_env: str = "development"
    debug: bool = False
    database_url: str

    model_config = SettingsConfigDict(
        env_file = BASE_DIR / ".env",
        env_file_encoding = "utf-8",
        extra = "ignore",
    )

@lru_cache
def get_settings() -> Settings:
    """
    获取应用配置单例。

    Returns:
        解析后的应用配置。
    """
    return Settings()

settings = get_settings()


