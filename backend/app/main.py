from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin.keys import router as admin_keys_router
from app.api.errors import register_exception_handlers
from app.config import get_settings
from app.db.session import engine

EXPOSED_HEADERS = ["X-Gateway-Deployment", "X-Request-Id"]


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application-wide resources: dispose the DB engine on shutdown."""
    yield
    await engine.dispose()


async def healthz() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=EXPOSED_HEADERS,
    )
    register_exception_handlers(app)
    app.add_api_route("/healthz", healthz, methods=["GET"])
    app.include_router(admin_keys_router)
    return app


app = create_app()
