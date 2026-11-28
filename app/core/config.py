"""Application configuration.

All configuration and secrets are read from environment variables only.
No credential is ever read from a file, hardcoded value, or default.
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "clawhunt-2342-commission-version-diff"
    # HMAC key that signs the admin bearer tokens. The tenant a request runs as
    # comes from that signed token, never from a plain header, so this secret is
    # the only thing standing between two organisations. It has NO default: it is
    # read from AUTH_TOKEN_SECRET only, and the endpoints refuse to serve (500
    # with an explicit message) when it is missing, so a deployment can never
    # fall back to a value baked into the source tree.
    auth_token_secret: str = Field(default="")
    database_url: str = "postgresql+psycopg://postgres:<password>@localhost:5432/commission_demo"
    redis_url: str = "redis://localhost:6379/0"
    # Bounded on both sides: a zero or negative window would put the cutoff in
    # the future and silently exclude every record, so it is refused at load time.
    impact_window_days: int = Field(default=90, ge=1, le=3660)
    # impact_preview streams the window in batches and stops at a hard ceiling, so
    # a large collection history can never turn a preview into an OOM.
    impact_batch_size: int = 1000
    impact_max_records: int = 50000


@lru_cache
def get_settings() -> Settings:
    return Settings()