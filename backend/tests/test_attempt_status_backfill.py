"""The data migration that stores 200 on successful attempts recorded as NULL."""

import importlib.util
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from httpx import AsyncClient
from sqlalchemy import Connection, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RequestAttempt
from tests.helpers import CreateApiKey
from tests.usage_factory import SeedAttempt, add_request

VERSIONS = Path(__file__).parent.parent / "alembic" / "versions"
RANGE = {"from": "2026-03-10", "to": "2026-03-14"}
# (status_code, error) as rows were stored before the migration.
LEGACY: list[tuple[int | None, str | None]] = [
    (None, None),  # success
    (None, None),  # success
    (None, "timeout: timed out"),
    (503, "http: injected: status 503"),
    (429, None),
]


def _load_migration() -> ModuleType:
    [path] = VERSIONS.glob("*_backfill_successful_attempt_status.py")
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _run(session: AsyncSession, step: Callable[[], None]) -> None:
    """Run a migration step on the test's own connection, so it is rolled back."""

    def apply(connection: Connection) -> None:
        with Operations.context(MigrationContext.configure(connection)):
            step()

    await (await session.connection()).run_sync(apply)


async def _statuses(session: AsyncSession) -> list[int | None]:
    stmt = select(RequestAttempt.status_code).order_by(RequestAttempt.attempt_no)
    return list((await session.scalars(stmt)).all())


async def _stats(client: AsyncClient, headers: dict[str, str]) -> list[dict[str, Any]]:
    """Provider statistics with and without injected faults."""
    found = []
    for include_injected in ("true", "false"):
        params = {**RANGE, "include_injected": include_injected}
        response = await client.get("/admin/usage/providers", params=params, headers=headers)
        assert response.status_code == 200, response.text
        found.append(response.json())
    return found


async def test_backfill_leaves_provider_stats_unchanged(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    key, _ = await create_api_key()
    attempts = [SeedAttempt(status_code=status, error=error) for status, error in LEGACY]
    created_at = datetime(2026, 3, 11, 12, tzinfo=UTC)
    await add_request(
        db_session, api_key=key, alias="m", created_at=created_at, attempts=attempts
    )
    before = await _stats(client, admin_headers)
    assert [s["by_vendor"][0]["failures"] for s in before] == [3, 2]
    migration = _load_migration()

    await _run(db_session, migration.upgrade)

    assert await _statuses(db_session) == [200, 200, None, 503, 429]
    assert await _stats(client, admin_headers) == before

    await _run(db_session, migration.downgrade)

    assert await _statuses(db_session) == [None, None, None, 503, 429]
    assert await _stats(client, admin_headers) == before
