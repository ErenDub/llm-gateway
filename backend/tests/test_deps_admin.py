import pytest
from fastapi import Depends, FastAPI
from httpx import AsyncClient, Response
from pydantic import SecretStr

from app.api.deps import require_admin
from app.config import Settings, get_settings

ADMIN_PATH = "/_test/admin"


async def _admin_only() -> dict[str, bool]:
    return {"ok": True}


@pytest.fixture
def app(app: FastAPI) -> FastAPI:
    """Shared app plus a test-only admin-protected route."""
    app.add_api_route(
        ADMIN_PATH, _admin_only, methods=["GET"], dependencies=[Depends(require_admin)]
    )
    return app


@pytest.fixture
def unconfigured_client(app: FastAPI, client: AsyncClient, test_settings: Settings) -> AsyncClient:
    """Client for an app whose admin token is not configured (empty)."""
    unconfigured = test_settings.model_copy(update={"admin_token": SecretStr("")})
    app.dependency_overrides[get_settings] = lambda: unconfigured
    return client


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


async def test_basic_scheme_is_rejected(client: AsyncClient, admin_headers: dict[str, str]) -> None:
    basic = admin_headers["Authorization"].replace("Bearer", "Basic", 1)
    _assert_unauthorized(await client.get(ADMIN_PATH, headers={"Authorization": basic}))


async def test_correct_token_is_accepted(
    client: AsyncClient, admin_headers: dict[str, str]
) -> None:
    response = await client.get(ADMIN_PATH, headers=admin_headers)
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
