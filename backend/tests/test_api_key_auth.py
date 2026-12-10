from datetime import UTC, datetime, timedelta
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import INVALID_KEY_MESSAGE, AuthenticatedKey, require_api_key
from app.db import ApiKey
from tests.helpers import CreateApiKey, assert_openai_error

PROTECTED_PATH = "/_test/protected"
UNKNOWN_GW_KEY = "gw_" + "A" * 43


async def _protected(key: Annotated[AuthenticatedKey, Depends(require_api_key)]) -> dict[str, str]:
    return {"id": str(key.id), "name": key.name}


@pytest.fixture
def app(app: FastAPI) -> FastAPI:
    """Shared app plus a test-only route protected by require_api_key."""
    app.add_api_route(PROTECTED_PATH, _protected, methods=["GET"])
    return app


async def _get(client: AsyncClient, authorization: str | None = None) -> Response:
    headers = {} if authorization is None else {"Authorization": authorization}
    return await client.get(PROTECTED_PATH, headers=headers)


def _assert_auth_error(resp: Response) -> dict[str, object]:
    error = assert_openai_error(resp, 401, "invalid_request_error")
    assert error["code"] == "invalid_api_key"
    return error


async def _db_now(session: AsyncSession) -> datetime:
    """Postgres now(): fixed for the whole test, since each test runs in one transaction."""
    now: datetime | None = await session.scalar(select(func.now()))
    assert now is not None
    return now


async def _last_used_at(session: AsyncSession, key: ApiKey) -> datetime | None:
    """Read last_used_at straight from the DB, bypassing the identity map."""
    return await session.scalar(select(ApiKey.last_used_at).where(ApiKey.id == key.id))


# --- rejected requests ---


async def test_missing_header_is_rejected(client: AsyncClient) -> None:
    _assert_auth_error(await _get(client))


async def test_basic_scheme_is_rejected(client: AsyncClient) -> None:
    _assert_auth_error(await _get(client, "Basic xyz"))


@pytest.mark.parametrize(
    "authorization", ["Bearer abc", "Bearer sk-" + "a" * 48], ids=["short", "openai-style"]
)
async def test_malformed_key_is_rejected(client: AsyncClient, authorization: str) -> None:
    error = _assert_auth_error(await _get(client, authorization))
    assert error["message"] == INVALID_KEY_MESSAGE


async def test_unknown_key_is_rejected(client: AsyncClient) -> None:
    error = _assert_auth_error(await _get(client, f"Bearer {UNKNOWN_GW_KEY}"))
    assert error["message"] == "Incorrect API key provided."


async def test_revoked_key_looks_like_unknown_key(
    client: AsyncClient, create_api_key: CreateApiKey, db_session: AsyncSession
) -> None:
    model, plain = await create_api_key()
    model.revoked_at = datetime.now(UTC)
    await db_session.commit()

    revoked = await _get(client, f"Bearer {plain}")
    unknown = await _get(client, f"Bearer {UNKNOWN_GW_KEY}")

    _assert_auth_error(revoked)
    assert revoked.json() == unknown.json()


# --- accepted requests ---


async def test_valid_key_is_accepted(client: AsyncClient, create_api_key: CreateApiKey) -> None:
    model, plain = await create_api_key("my-service")

    resp = await _get(client, f"Bearer {plain}")

    assert resp.status_code == 200
    assert resp.json() == {"id": str(model.id), "name": "my-service"}


# --- last_used_at throttling ---


async def test_last_used_at_set_on_first_use(
    client: AsyncClient, create_api_key: CreateApiKey, db_session: AsyncSession
) -> None:
    model, plain = await create_api_key()
    assert await _last_used_at(db_session, model) is None

    assert (await _get(client, f"Bearer {plain}")).status_code == 200

    assert await _last_used_at(db_session, model) == await _db_now(db_session)


@pytest.mark.parametrize(
    ("age", "expect_updated"),
    [(timedelta(seconds=10), False), (timedelta(minutes=2), True)],
    ids=["recent-throttled", "stale-updated"],
)
async def test_last_used_at_is_throttled(
    client: AsyncClient,
    create_api_key: CreateApiKey,
    db_session: AsyncSession,
    age: timedelta,
    expect_updated: bool,
) -> None:
    model, plain = await create_api_key()
    now = await _db_now(db_session)
    previous = now - age
    model.last_used_at = previous
    await db_session.commit()

    assert (await _get(client, f"Bearer {plain}")).status_code == 200

    expected = now if expect_updated else previous
    assert await _last_used_at(db_session, model) == expected
