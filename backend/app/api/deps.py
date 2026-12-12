"""Shared FastAPI dependencies."""

import logging
import uuid
from dataclasses import dataclass
from datetime import timedelta
from functools import cache
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import func

from app.api.errors import authentication_error
from app.catalog import Catalog
from app.config import Settings, get_settings
from app.db.models import ApiKey
from app.db.session import get_session
from app.middleware import REQUEST_ID_STATE_KEY
from app.providers.registry import ProviderRegistry
from app.routing import FaultInjector, Router
from app.security.keys import hash_key, looks_like_key, safe_equals

logger = logging.getLogger(__name__)

MISSING_KEY_MESSAGE = "You didn't provide an API key. Use 'Authorization: Bearer <key>'."
INVALID_KEY_MESSAGE = "Incorrect API key provided."
LAST_USED_THROTTLE = timedelta(seconds=60)
INVALID_ADMIN_TOKEN_MESSAGE = "Invalid admin token."

# auto_error=False: we raise our own OpenAI-format errors; Swagger still shows "Authorize".
bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedKey:
    """The API key that authenticated the current request."""

    id: uuid.UUID
    name: str


async def _find_active_key(session: AsyncSession, key_hash: str) -> ApiKey | None:
    stmt = select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.revoked_at.is_(None))
    return (await session.execute(stmt)).scalar_one_or_none()


async def _touch_last_used(session: AsyncSession, key_id: uuid.UUID) -> None:
    """Set last_used_at to now, at most once per throttle window, in one UPDATE."""
    stmt = (
        update(ApiKey)
        .where(
            ApiKey.id == key_id,
            or_(
                ApiKey.last_used_at.is_(None),
                ApiKey.last_used_at < func.now() - LAST_USED_THROTTLE,
            ),
        )
        .values(last_used_at=func.now())
    )
    await session.execute(stmt)
    await session.commit()


async def require_api_key(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[AsyncSession, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthenticatedKey:
    """Authenticate the request by its `Authorization: Bearer <key>` header."""
    if credentials is None:
        raise authentication_error(MISSING_KEY_MESSAGE)
    key = credentials.credentials
    if not looks_like_key(key):
        raise authentication_error(INVALID_KEY_MESSAGE)
    key_hash = hash_key(key, settings.key_pepper.get_secret_value())
    api_key = await _find_active_key(session, key_hash)
    if api_key is None:
        raise authentication_error(INVALID_KEY_MESSAGE)
    await _touch_last_used(session, api_key.id)
    return AuthenticatedKey(id=api_key.id, name=api_key.name)


@cache
def _warn_admin_token_unset() -> None:
    """Log (once per process) that admin endpoints are locked because no token is set."""
    logger.warning("ADMIN_TOKEN is not set; all admin requests will be rejected.")


async def require_admin(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Authorize admin requests by comparing the Bearer token to ADMIN_TOKEN."""
    admin_token = settings.admin_token.get_secret_value()
    if not admin_token:
        _warn_admin_token_unset()
        raise authentication_error(INVALID_ADMIN_TOKEN_MESSAGE)
    if credentials is None or not safe_equals(credentials.credentials, admin_token):
        raise authentication_error(INVALID_ADMIN_TOKEN_MESSAGE)


def get_catalog(request: Request) -> Catalog:
    """Return the model catalog loaded at startup (see app.main.lifespan)."""
    catalog: Catalog = request.app.state.catalog
    return catalog


def get_providers(request: Request) -> ProviderRegistry:
    """Return the provider registry built at startup (see app.main.lifespan)."""
    providers: ProviderRegistry = request.app.state.providers
    return providers


def get_router(request: Request) -> Router:
    """Return the deployment router built at startup (see app.main.lifespan)."""
    router: Router = request.app.state.router
    return router


def get_faults(request: Request) -> FaultInjector:
    """Return the fault injector built at startup (see app.main.lifespan)."""
    faults: FaultInjector = request.app.state.faults
    return faults


def get_request_id(request: Request) -> str:
    """Return the server-generated request id set by RequestIdMiddleware."""
    request_id: str = getattr(request.state, REQUEST_ID_STATE_KEY)
    return request_id
