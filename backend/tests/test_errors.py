from collections.abc import AsyncIterator

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient, Response
from pydantic import BaseModel

from app.api.errors import model_not_found
from app.main import create_app

SECRET = "super secret internal detail"


class Item(BaseModel):
    name: str
    count: int


async def _raise_model_not_found() -> None:
    raise model_not_found("foo")


async def _raise_forbidden() -> None:
    raise HTTPException(status_code=403, detail="Forbidden")


async def _raise_runtime_error() -> None:
    raise RuntimeError(SECRET)


async def _create_item(item: Item) -> Item:
    return item


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app()
    app.add_api_route("/test/model-not-found", _raise_model_not_found, methods=["GET"])
    app.add_api_route("/test/forbidden", _raise_forbidden, methods=["GET"])
    app.add_api_route("/test/boom", _raise_runtime_error, methods=["GET"])
    app.add_api_route("/test/items", _create_item, methods=["POST"])
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


def assert_openai_error(resp: Response, status: int, error_type: str) -> dict[str, object]:
    assert resp.status_code == status
    body = resp.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert set(error) == {"message", "type", "param", "code"}
    assert isinstance(error["message"], str) and error["message"]
    assert error["type"] == error_type
    return dict(error)


async def test_gateway_error(client: AsyncClient) -> None:
    resp = await client.get("/test/model-not-found")
    error = assert_openai_error(resp, 404, "invalid_request_error")
    assert error["code"] == "model_not_found"
    assert error["param"] == "model"


async def test_http_exception(client: AsyncClient) -> None:
    resp = await client.get("/test/forbidden")
    error = assert_openai_error(resp, 403, "invalid_request_error")
    assert error["message"] == "Forbidden"


async def test_unknown_route(client: AsyncClient) -> None:
    resp = await client.get("/does-not-exist")
    assert_openai_error(resp, 404, "invalid_request_error")


async def test_wrong_method(client: AsyncClient) -> None:
    resp = await client.delete("/healthz")
    assert_openai_error(resp, 405, "invalid_request_error")


async def test_invalid_body_field(client: AsyncClient) -> None:
    resp = await client.post("/test/items", json={"name": "x", "count": "many"})
    error = assert_openai_error(resp, 400, "invalid_request_error")
    assert error["param"] == "count"
    assert error["code"] is None
    assert str(error["message"]).startswith("count: ")


async def test_malformed_json(client: AsyncClient) -> None:
    resp = await client.post(
        "/test/items",
        content=b'{"name": "x",',
        headers={"Content-Type": "application/json"},
    )
    assert_openai_error(resp, 400, "invalid_request_error")


async def test_unhandled_exception(client: AsyncClient) -> None:
    resp = await client.get("/test/boom")
    error = assert_openai_error(resp, 500, "server_error")
    assert error["message"] == "Internal server error"
    assert SECRET not in resp.text
    assert "Traceback" not in resp.text
