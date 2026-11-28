"""FastAPI application entry point."""
from __future__ import annotations

from fastapi import FastAPI

from app.core.config import get_settings
from app.commission.api.version_diff import router as commission_router


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ClawHunt 2342 - commission rule version diff",
        version="1.0.0",
        description="会员空间平台 · 提成规则版本对比与影响预估接口",
    )
    app.include_router(commission_router)

    @app.get("/health", tags=["system"])
    def health() -> dict:
        return {"status": "ok", "app": settings.app_name}
    return app


app = create_app()