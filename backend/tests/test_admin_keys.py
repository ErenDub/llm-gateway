import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import ApiKey
from app.security.keys import hash_key
from tests.helpers import CreateApiKey, assert_openai_error

KEYS_PATH = "/admin/keys"
SECRET_FIELDS = {"key", "key_hash"}


def _key_path(key_id: object) -> str:
    return f"{KEYS_PATH}/{key_id}"


def _assert_no_secrets(item: dict[str, Any]) -> None:
    assert SECRET_FIELDS.isdisjoint(item)


async def _create(client: AsyncClient, headers: dict[str, str], name: str = "k") -> Response:
    return await client.post(KEYS_PATH, json={"name": name}, headers=headers)


# --- create ---


async def test_create_returns_plain_key_once(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    resp = await _create(client, admin_headers, "ci-bot")

    assert resp.status_code == 201
    assert resp.headers["cache-control"] == "no-store"
    body = resp.json()
    assert body["name"] == "ci-bot"
    assert body["status"] == "active"
    assert body["revoked_at"] is None
    assert body["key"].startswith("gw_")
    assert body["prefix"] == body["key"][:12]
    assert "key_hash" not in body


async def test_create_stores_only_hash(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    body = (await _create(client, admin_headers)).json()

    row = await db_session.get(ApiKey, uuid.UUID(body["id"]))
    assert row is not None
    pepper = test_settings.key_pepper.get_secret_value()
    assert row.key_hash == hash_key(body["key"], pepper)
    assert body["key"] not in {row.key_hash, row.key_prefix, row.name}


# --- list ---


async def test_list_hides_secrets_and_orders_newest_first(
    client: AsyncClient,
    admin_headers: dict[str, str],
    create_api_key: CreateApiKey,
    db_session: AsyncSession,
) -> None:
    # now() is fixed per transaction and each test runs in one, so set distinct times.
    base = datetime(2026, 1, 1, tzinfo=UTC)
    names = ["oldest", "middle", "newest"]
    for offset, name in enumerate(names):
        model, _ = await create_api_key(name)
        model.created_at = base + timedelta(minutes=offset)
    await db_session.commit()

    resp = await client.get(KEYS_PATH, headers=admin_headers)

    assert resp.status_code == 200
    data = resp.json()["data"]
    assert [item["name"] for item in data] == list(reversed(names))
    for item in data:
        _assert_no_secrets(item)


async def test_list_reports_status(
    client: AsyncClient, admin_headers: dict[str, str], create_api_key: CreateApiKey
) -> None:
    active, _ = await create_api_key("active-key")
    revoked, _ = await create_api_key("revoked-key")
    await client.delete(_key_path(revoked.id), headers=admin_headers)

    data = (await client.get(KEYS_PATH, headers=admin_headers)).json()["data"]

    statuses = {item["id"]: item["status"] for item in data}
    assert statuses == {str(active.id): "active", str(revoked.id): "revoked"}


# --- revoke ---


async def test_revoke_marks_key_revoked(
    client: AsyncClient, admin_headers: dict[str, str], create_api_key: CreateApiKey
) -> None:
    model, _ = await create_api_key()

    resp = await client.delete(_key_path(model.id), headers=admin_headers)

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == str(model.id)
    assert body["status"] == "revoked"
    assert body["revoked_at"] is not None
    _assert_no_secrets(body)


async def test_revoke_is_idempotent(
    client: AsyncClient, admin_headers: dict[str, str], create_api_key: CreateApiKey
) -> None:
    model, _ = await create_api_key()

    first = await client.delete(_key_path(model.id), headers=admin_headers)
    second = await client.delete(_key_path(model.id), headers=admin_headers)

    assert second.status_code == 200
    assert second.json()["status"] == "revoked"
    assert second.json()["revoked_at"] == first.json()["revoked_at"]


async def test_revoke_unknown_key_is_404(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    resp = await client.delete(_key_path(uuid.uuid4()), headers=admin_headers)
    assert_openai_error(resp, 404, "invalid_request_error")


async def test_revoke_invalid_uuid_is_400(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    resp = await client.delete(_key_path("not-a-uuid"), headers=admin_headers)
    assert_openai_error(resp, 400, "invalid_request_error")


# --- validation ---


@pytest.mark.parametrize("name", ["", "   ", "x" * 101], ids=["empty", "blank", "too-long"])
async def test_create_rejects_invalid_name(
    client: AsyncClient, admin_headers: dict[str, str], name: str
) -> None:
    resp = await _create(client, admin_headers, name)
    error = assert_openai_error(resp, 400, "invalid_request_error")
    assert error["param"] == "name"


# --- auth ---

ENDPOINTS = [
    ("POST", KEYS_PATH),
    ("GET", KEYS_PATH),
    ("DELETE", _key_path("00000000-0000-0000-0000-000000000000")),
]
BAD_AUTH = [
    pytest.param({}, id="no-token"),
    pytest.param({"Authorization": "Bearer wrong-token"}, id="wrong-token"),
]


@pytest.mark.parametrize("headers", BAD_AUTH)
@pytest.mark.parametrize(("method", "path"), ENDPOINTS, ids=["create", "list", "revoke"])
async def test_endpoints_require_admin_token(
    client: AsyncClient, method: str, path: str, headers: dict[str, str]
) -> None:
    resp = await client.request(method, path, json={"name": "k"}, headers=headers)
    assert_openai_error(resp, 401, "invalid_request_error")
