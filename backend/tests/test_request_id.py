import uuid
from collections.abc import AsyncIterator
from typing import Annotated

import pytest_asyncio
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient, Response

from app.api.deps import get_request_id
from app.main import create_app
from app.middleware import REQUEST_ID_HEADER


async def _echo_request_id(request_id: Annotated[str, Depends(get_request_id)]) -> dict[str, str]:
    return {"request_id": request_id}


async def _needs_int(n: int) -> dict[str, int]:
    return {"n": n}


async def _boom() -> None:
    raise RuntimeError("boom")


def _build_app() -> FastAPI:
    app = create_app()
    app.add_api_route("/_test/request-id", _echo_request_id, methods=["GET"])
    app.add_api_route("/_test/validate", _needs_int, methods=["GET"])
    app.add_api_route("/_test/boom", _boom, methods=["GET"])
    return app


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=_build_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


def _request_id(response: Response) -> uuid.UUID:
    parsed = uuid.UUID(response.headers[REQUEST_ID_HEADER])
    assert parsed.version == 4
    return parsed


async def _assert_unique_ids(client: AsyncClient, path: str, status: int) -> None:
    first = await client.get(path)
    second = await client.get(path)
    assert first.status_code == status
    assert second.status_code == status
    assert _request_id(first) != _request_id(second)


async def test_healthz_has_unique_request_id(client: AsyncClient) -> None:
    await _assert_unique_ids(client, "/healthz", 200)


async def test_not_found_has_unique_request_id(client: AsyncClient) -> None:
    await _assert_unique_ids(client, "/does-not-exist", 404)


async def test_validation_error_has_unique_request_id(client: AsyncClient) -> None:
    await _assert_unique_ids(client, "/_test/validate?n=abc", 400)


async def test_unhandled_error_has_request_id(client: AsyncClient) -> None:
    response = await client.get("/_test/boom")

    assert response.status_code == 500
    assert response.json()["error"]["type"] == "server_error"
    _request_id(response)


async def test_client_supplied_request_id_is_ignored(client: AsyncClient) -> None:
    sent = str(uuid.uuid4())

    response = await client.get("/healthz", headers={REQUEST_ID_HEADER: sent})

    assert response.headers[REQUEST_ID_HEADER] != sent
    _request_id(response)


async def test_dependency_matches_response_header(client: AsyncClient) -> None:
    response = await client.get("/_test/request-id")

    assert response.json()["request_id"] == response.headers[REQUEST_ID_HEADER]
