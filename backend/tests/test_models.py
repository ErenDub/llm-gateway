"""Tests for the OpenAI-compatible GET /v1/models endpoints."""

from datetime import UTC, datetime

from fastapi import FastAPI
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import Catalog
from app.db import ApiKey
from tests.helpers import CreateApiKey, assert_openai_error

FIXTURE_ALIASES = ["test-chat", "test-single"]


def _catalog(app: FastAPI) -> Catalog:
    catalog: Catalog = app.state.catalog
    return catalog


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


async def _valid_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain = await create_api_key()
    return _bearer(plain)


def _assert_invalid_key(resp: Response) -> None:
    error = assert_openai_error(resp, 401, "invalid_request_error")
    assert error["code"] == "invalid_api_key"


def _hidden_catalog_values(catalog: Catalog) -> set[str]:
    """Internal deployment details that must never leak through /v1/models."""
    values: set[str] = set()
    for d in catalog.all_deployments():
        values |= {d.name, d.provider, d.model_id}
        values |= {str(d.input_price_per_1m), str(d.output_price_per_1m)}
    return values


# --- auth ---


async def test_list_without_key_is_rejected(client: AsyncClient) -> None:
    _assert_invalid_key(await client.get("/v1/models"))


async def test_list_with_revoked_key_is_rejected(
    client: AsyncClient, create_api_key: CreateApiKey, db_session: AsyncSession
) -> None:
    model, plain = await create_api_key()
    model.revoked_at = datetime.now(UTC)
    await db_session.commit()

    _assert_invalid_key(await client.get("/v1/models", headers=_bearer(plain)))


# --- list ---


async def test_list_returns_aliases_in_catalog_order(
    app: FastAPI, client: AsyncClient, create_api_key: CreateApiKey
) -> None:
    resp = await client.get("/v1/models", headers=await _valid_headers(create_api_key))

    assert resp.status_code == 200
    body = resp.json()
    assert body["object"] == "list"
    assert [m["id"] for m in body["data"]] == FIXTURE_ALIASES
    loaded_at = _catalog(app).loaded_at
    for model in body["data"]:
        assert model["object"] == "model"
        assert model["owned_by"] == "gateway"
        assert type(model["created"]) is int
        assert model["created"] == loaded_at


async def test_list_hides_deployment_details(
    app: FastAPI, client: AsyncClient, create_api_key: CreateApiKey
) -> None:
    resp = await client.get("/v1/models", headers=await _valid_headers(create_api_key))

    assert resp.status_code == 200
    leaked = {value for value in _hidden_catalog_values(_catalog(app)) if value in resp.text}
    assert leaked == set()


async def test_list_updates_last_used_at(
    client: AsyncClient, create_api_key: CreateApiKey, db_session: AsyncSession
) -> None:
    model, plain = await create_api_key()

    assert (await client.get("/v1/models", headers=_bearer(plain))).status_code == 200

    last_used = await db_session.scalar(select(ApiKey.last_used_at).where(ApiKey.id == model.id))
    assert last_used is not None
    assert last_used == await db_session.scalar(select(func.now()))


# --- retrieve ---


async def test_retrieve_known_model(
    app: FastAPI, client: AsyncClient, create_api_key: CreateApiKey
) -> None:
    resp = await client.get("/v1/models/test-chat", headers=await _valid_headers(create_api_key))

    assert resp.status_code == 200
    assert resp.json() == {
        "id": "test-chat",
        "object": "model",
        "created": _catalog(app).loaded_at,
        "owned_by": "gateway",
    }


async def test_retrieve_unknown_model_is_404(
    client: AsyncClient, create_api_key: CreateApiKey
) -> None:
    resp = await client.get("/v1/models/nope", headers=await _valid_headers(create_api_key))

    error = assert_openai_error(resp, 404, "invalid_request_error")
    assert error["code"] == "model_not_found"
    assert error["param"] == "model"
