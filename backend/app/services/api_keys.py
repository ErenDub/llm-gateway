"""API key lifecycle operations. Framework-agnostic: no FastAPI imports."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey
from app.security.keys import display_prefix, generate_key, hash_key


async def create_key(session: AsyncSession, name: str, pepper: str) -> tuple[ApiKey, str]:
    """Create and persist a new key. Returns the model and the plain key (shown once)."""
    plain_key = generate_key()
    api_key = ApiKey(
        name=name,
        key_prefix=display_prefix(plain_key),
        key_hash=hash_key(plain_key, pepper),
    )
    session.add(api_key)
    await session.commit()
    await session.refresh(api_key)
    return api_key, plain_key


async def list_keys(session: AsyncSession) -> list[ApiKey]:
    """Return all keys, newest first."""
    result = await session.scalars(select(ApiKey).order_by(ApiKey.created_at.desc()))
    return list(result.all())


async def revoke_key(session: AsyncSession, key_id: uuid.UUID) -> ApiKey | None:
    """Revoke a key idempotently. Returns None if the key does not exist."""
    api_key = await session.get(ApiKey, key_id)
    if api_key is None:
        return None
    if api_key.revoked_at is None:
        api_key.revoked_at = datetime.now(UTC)
        await session.commit()
        await session.refresh(api_key)
    return api_key
