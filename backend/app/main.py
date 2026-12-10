import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin.catalog import router as admin_catalog_router
from app.api.admin.keys import router as admin_keys_router
from app.api.errors import register_exception_handlers
from app.api.v1.models import router as v1_models_router
from app.catalog import Catalog, CatalogError, load_catalog
from app.config import get_settings
from app.db.session import engine
from app.logging_config import setup_logging

logger = logging.getLogger(__name__)

EXPOSED_HEADERS = ["X-Gateway-Deployment", "X-Request-Id"]


def _load_catalog_or_fail() -> Catalog:
    """Load the model catalog; log and re-raise on error so the app refuses to start."""
    path = get_settings().catalog_path
    try:
        catalog = load_catalog(path)
    except CatalogError:
        logger.exception("Failed to load model catalog from %s", path)
        raise
    logger.info("Loaded model catalog from %s: aliases=%s", path, catalog.aliases())
    return catalog


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Load the catalog on startup; dispose the DB engine on shutdown."""
    app.state.catalog = _load_catalog_or_fail()
    yield
    await engine.dispose()


async def healthz() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""
    settings = get_settings()
    setup_logging(settings.log_level)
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
    app.include_router(admin_catalog_router)
    app.include_router(v1_models_router)
    return app


app = create_app()
