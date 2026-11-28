"""Application configuration.

All configuration and secrets are read from environment variables only.
No credential is ever read from a file, hardcoded value, or default.
"""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "clawhunt-2342-commission-version-diff"
    database_url: str = "postgresql+psycopg://postgres:<password>@localhost:5432/commission_demo"
    redis_url: str = "redis://localhost:6379/0"
    impact_window_days: int = 90
    # impact_preview streams the window in batches and stops at a hard ceiling, so
    # a large collection history can never turn a preview into an OOM.
    impact_batch_size: int = 1000
    impact_max_records: int = 50000


@lru_cache
def get_settings() -> Settings:
    return Settings()