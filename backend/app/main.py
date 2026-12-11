import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.admin.catalog import router as admin_catalog_router
from app.api.admin.keys import router as admin_keys_router
from app.api.errors import register_exception_handlers
from app.api.v1.chat import router as v1_chat_router
from app.api.v1.models import router as v1_models_router
from app.catalog import Catalog, CatalogError, load_catalog
from app.config import Settings, get_settings
from app.db.session import engine
from app.logging_config import setup_logging
from app.middleware import RequestIdMiddleware
from app.providers.registry import ProviderRegistry, build_registry
from app.routing import Router

logger = logging.getLogger(__name__)

EXPOSED_HEADERS = ["X-Gateway-Deployment", "X-Gateway-Attempts", "X-Request-Id"]
MISSING_PEPPER_MESSAGE = (
    "KEY_PEPPER must be set; generate one with "
    "python3 -c 'import secrets; print(secrets.token_urlsafe(32))'"
)


def _check_secrets_or_fail(settings: Settings) -> None:
    """Refuse to start without KEY_PEPPER; warn if ADMIN_TOKEN is unset."""
    if not settings.key_pepper.get_secret_value():
        raise RuntimeError(MISSING_PEPPER_MESSAGE)
    if not settings.admin_token.get_secret_value():
        logger.warning("ADMIN_TOKEN is not set; all admin endpoints will reject requests.")


def _load_catalog_or_fail(settings: Settings) -> Catalog:
    """Load the model catalog; log and re-raise on error so the app refuses to start."""
    path = settings.catalog_path
    try:
        catalog = load_catalog(path)
    except CatalogError:
        logger.exception("Failed to load model catalog from %s", path)
        raise
    logger.info("Loaded model catalog from %s: aliases=%s", path, catalog.aliases())
    return catalog


def _build_registry_or_fail(settings: Settings, catalog: Catalog) -> ProviderRegistry:
    """Build the provider registry; refuse to start if the catalog uses an unknown provider."""
    if not settings.kodikrouter_api_key.get_secret_value():
        logger.warning("KODIKROUTER_API_KEY is not set; upstream chat requests will fail.")
    registry = build_registry(settings)
    missing = catalog.providers() - registry.names()
    if missing:
        raise RuntimeError(
            f"catalog references unregistered providers: {sorted(missing)}; "
            f"registered: {sorted(registry.names())}"
        )
    return registry


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Load the catalog, providers and router on startup; release resources on shutdown."""
    settings = get_settings()
    _check_secrets_or_fail(settings)
    catalog = _load_catalog_or_fail(settings)
    registry = _build_registry_or_fail(settings, catalog)
    app.state.catalog = catalog
    app.state.providers = registry
    app.state.router = Router(catalog, registry)
    try:
        yield
    finally:
        await registry.aclose_all()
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
    # Added last so it is the outermost user middleware (covers CORS preflights too).
    app.add_middleware(RequestIdMiddleware)
    register_exception_handlers(app)
    app.add_api_route("/healthz", healthz, methods=["GET"])
    app.include_router(admin_keys_router)
    app.include_router(admin_catalog_router)
    app.include_router(v1_models_router)
    app.include_router(v1_chat_router)
    return app


app = create_app()
