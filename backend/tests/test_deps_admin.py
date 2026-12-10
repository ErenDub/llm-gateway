from collections.abc import AsyncIterator

import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient, Response

from app.api.deps import require_admin
from app.config import Settings, get_settings
from app.main import create_app

ADMIN_TOKEN = "test-admin-token"
ADMIN_PATH = "/_test/admin"


async def _admin_only() -> dict[str, bool]:
    return {"ok": True}


def _make_client(admin_token: str) -> AsyncClient:
    app = create_app()
    app.add_api_route(
        ADMIN_PATH, _admin_only, methods=["GET"], dependencies=[Depends(require_admin)]
    )
    app.dependency_overrides[get_settings] = lambda: Settings(admin_token=admin_token)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async with _make_client(ADMIN_TOKEN) as c:
        yield c


@pytest.fixture
async def unconfigured_client() -> AsyncIterator[AsyncClient]:
    async with _make_client("") as c:
        yield c


def _assert_unauthorized(response: Response) -> None:
    assert response.status_code == 401
    assert response.json() == {
        "error": {
            "message": "Invalid admin token.",
            "type": "invalid_request_error",
            "param": None,
            "code": "invalid_api_key",
        }
    }


async def test_missing_header_is_rejected(client: AsyncClient) -> None:
    _assert_unauthorized(await client.get(ADMIN_PATH))


async def test_wrong_token_is_rejected(client: AsyncClient) -> None:
    response = await client.get(ADMIN_PATH, headers={"Authorization": "Bearer nope"})
    _assert_unauthorized(response)


async def test_basic_scheme_is_rejected(client: AsyncClient) -> None:
    headers = {"Authorization": f"Basic {ADMIN_TOKEN}"}
    _assert_unauthorized(await client.get(ADMIN_PATH, headers=headers))


async def test_correct_token_is_accepted(client: AsyncClient) -> None:
    headers = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
    response = await client.get(ADMIN_PATH, headers=headers)
    assert response.status_code == 200
    assert response.json() == {"ok": True}


async def test_empty_configured_token_rejects_empty_bearer(
    unconfigured_client: AsyncClient,
) -> None:
    response = await unconfigured_client.get(ADMIN_PATH, headers={"Authorization": "Bearer "})
    _assert_unauthorized(response)


async def test_empty_configured_token_rejects_any_bearer(
    unconfigured_client: AsyncClient,
) -> None:
    headers = {"Authorization": "Bearer anything"}
    _assert_unauthorized(await unconfigured_client.get(ADMIN_PATH, headers=headers))
