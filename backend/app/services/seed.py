"""Seeding of the demo API key. Framework-agnostic: no FastAPI imports."""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey
from app.services.api_keys import create_key, revoke_key

DEMO_KEY_NAME = "demo"


@dataclass(frozen=True)
class SeedResult:
    """Outcome of seeding. `plain_key` is set only when a key was just created."""

    created: bool
    plain_key: str | None
    key_id: uuid.UUID
    message: str


async def _active_demo_key_ids(session: AsyncSession) -> list[uuid.UUID]:
    """Return the ids of the non-revoked demo keys, newest first."""
    result = await session.scalars(
        select(ApiKey.id)
        .where(ApiKey.name == DEMO_KEY_NAME, ApiKey.revoked_at.is_(None))
        .order_by(ApiKey.created_at.desc())
    )
    return list(result.all())


async def seed_demo_key(session: AsyncSession, pepper: str, rotate: bool) -> SeedResult:
    """Ensure an active demo key exists; with `rotate`, replace all active ones."""
    if not pepper:
        raise ValueError("pepper must not be empty")  # before anything gets revoked
    active = await _active_demo_key_ids(session)
    if active and not rotate:
        message = (
            f'An active "{DEMO_KEY_NAME}" key already exists. The plain key is only shown at '
            "creation; run again with --rotate to replace it."
        )
        return SeedResult(created=False, plain_key=None, key_id=active[0], message=message)
    for key_id in active:
        await revoke_key(session, key_id)
    api_key, plain_key = await create_key(session, DEMO_KEY_NAME, pepper)
    message = f'Created a new "{DEMO_KEY_NAME}" API key.'
    if active:
        message += f" Revoked {len(active)} previous one(s)."
    return SeedResult(created=True, plain_key=plain_key, key_id=api_key.id, message=message)
