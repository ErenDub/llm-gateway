"""Tests for the demo key seeding service and its command line script."""

from unittest.mock import AsyncMock, Mock

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.services.api_keys import list_keys
from app.services.seed import SeedResult, seed_demo_key
from scripts import seed as script
from tests.helpers import CreateApiKey


@pytest.fixture
def pepper(test_settings: Settings) -> str:
    return test_settings.key_pepper.get_secret_value()


async def _models_status(client: AsyncClient, key: str) -> int:
    response = await client.get("/v1/models", headers={"Authorization": f"Bearer {key}"})
    return response.status_code


async def test_first_run_creates_a_working_key(
    db_session: AsyncSession, client: AsyncClient, pepper: str
) -> None:
    result = await seed_demo_key(db_session, pepper, rotate=False)

    assert result.created
    assert result.plain_key is not None and result.plain_key.startswith("gw_")
    assert await _models_status(client, result.plain_key) == 200
    [api_key] = await list_keys(db_session)
    assert (api_key.id, api_key.name) == (result.key_id, "demo")


async def test_second_run_creates_nothing(db_session: AsyncSession, pepper: str) -> None:
    first = await seed_demo_key(db_session, pepper, rotate=False)

    second = await seed_demo_key(db_session, pepper, rotate=False)

    assert not second.created
    assert second.plain_key is None
    assert second.key_id == first.key_id
    assert "only shown at creation" in second.message
    assert "--rotate" in second.message
    assert len(await list_keys(db_session)) == 1


async def test_rotate_revokes_old_key_and_returns_a_new_one(
    db_session: AsyncSession, client: AsyncClient, pepper: str, create_api_key: CreateApiKey
) -> None:
    _, other_key = await create_api_key("someone-else")
    _, extra_demo_key = await create_api_key("demo")
    old = await seed_demo_key(db_session, pepper, rotate=True)
    assert old.plain_key is not None

    new = await seed_demo_key(db_session, pepper, rotate=True)

    assert new.created and new.plain_key is not None and new.key_id != old.key_id
    assert await _models_status(client, extra_demo_key) == 401
    assert await _models_status(client, old.plain_key) == 401
    assert await _models_status(client, new.plain_key) == 200
    assert await _models_status(client, other_key) == 200


async def test_revoked_demo_key_does_not_block_a_new_one(
    db_session: AsyncSession, pepper: str
) -> None:
    await seed_demo_key(db_session, pepper, rotate=False)
    [api_key] = await list_keys(db_session)
    api_key.revoked_at = api_key.created_at
    await db_session.commit()

    assert (await seed_demo_key(db_session, pepper, rotate=False)).created


async def test_empty_pepper_revokes_nothing(db_session: AsyncSession, pepper: str) -> None:
    await seed_demo_key(db_session, pepper, rotate=False)

    with pytest.raises(ValueError, match="pepper"):
        await seed_demo_key(db_session, "", rotate=True)

    [api_key] = await list_keys(db_session)
    assert api_key.revoked_at is None


def _run_script(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, seed: AsyncMock, *argv: str
) -> None:
    monkeypatch.setattr(script, "get_settings", lambda: settings)
    monkeypatch.setattr(script, "seed_demo_key", seed)
    monkeypatch.setattr(script, "engine", Mock(dispose=AsyncMock()))
    script.main(list(argv))


# The script tests are synchronous because main() starts its own event loop.
def test_script_prints_key_and_examples(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    result = SeedResult(created=True, plain_key="gw_plain", key_id=Mock(), message="Created.")
    seed = AsyncMock(return_value=result)

    _run_script(monkeypatch, test_settings, seed, "--rotate")

    out = capsys.readouterr().out
    assert seed.await_args is not None and seed.await_args.args[2] is True
    assert "Created." in out
    assert "API key (shown only once): gw_plain" in out
    assert "curl http://localhost:8000/v1/chat/completions" in out
    assert '"model": "fast-chat"' in out
    assert 'OpenAI(base_url="http://localhost:8000/v1", api_key="gw_plain")' in out
    assert "Admin token: see ADMIN_TOKEN in .env" in out
    assert test_settings.admin_token.get_secret_value() not in out


def test_script_prints_no_examples_without_a_new_key(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    result = SeedResult(created=False, plain_key=None, key_id=Mock(), message="Already there.")

    _run_script(monkeypatch, test_settings, AsyncMock(return_value=result))

    out = capsys.readouterr().out
    assert "Already there." in out
    assert "curl" not in out
    assert "Admin token: see ADMIN_TOKEN in .env" in out


def test_script_reports_unreachable_database(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    seed = AsyncMock(side_effect=ConnectionRefusedError())

    with pytest.raises(SystemExit) as exc_info:
        _run_script(monkeypatch, test_settings, seed)

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert captured.err == "Database not reachable — is it running? try: make up\n"
    assert captured.out == ""
