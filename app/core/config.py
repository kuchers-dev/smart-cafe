from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CAFE_",
        env_file=".env",
        extra="ignore",
    )

    app_name: str = "Smart Cafe"

    log_level: Literal[
        "DEBUG",
        "INFO",
        "WARNING",
        "ERROR",
        "CRITICAL",
    ] = "INFO"

    database_url: str = (
        "postgresql+asyncpg://cafe:cafe_dev@127.0.0.1:5432/cafe"
    )

    redis_url: str = "redis://127.0.0.1:6379/0"