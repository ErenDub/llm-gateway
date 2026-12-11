"""End-to-end tests for POST /v1/chat/completions (upstream mocked with respx)."""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from fastapi import FastAPI
from httpx import AsyncClient
from pydantic import SecretStr

from app.config import Settings
from app.providers.registry import build_registry
from app.routing import Router
from app.schemas.openai import ChatCompletionResponse
from tests.conftest import TEST_UPSTREAM_BASE_URL
from tests.helpers import CreateApiKey, assert_openai_error

ENDPOINT = "/v1/chat/completions"
ALIAS = "test-chat"
PRIMARY_DEPLOYMENT = "test-chat.primary"
PRIMARY_MODEL_ID = "vendor-a/model-1"
MESSAGES = [{"role": "user", "content": "hi"}]
VALID_REQUEST: dict[str, Any] = {"model": ALIAS, "messages": MESSAGES}
UPSTREAM_COMPLETION: dict[str, Any] = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "created": 1_700_000_000,
    "model": PRIMARY_MODEL_ID,
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "hello"},
            "finish_reason": "stop",
        }
    ],
    "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
}


@pytest.fixture
def upstream() -> Iterator[respx.Route]:
    """Mocked upstream chat endpoint; tests set its response or side effect."""
    with respx.mock(base_url=TEST_UPSTREAM_BASE_URL, assert_all_called=False) as router:
        yield router.post("/chat/completions", name="chat")


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


def _upstream_error(message: str) -> dict[str, Any]:
    return {"error": {"message": message, "type": "invalid_request_error", "code": None}}


def _assert_request_id(resp: httpx.Response) -> None:
    assert uuid.UUID(resp.headers["X-Request-Id"]).version == 4


def _assert_error(resp: httpx.Response, status: int, error_type: str) -> dict[str, object]:
    error = assert_openai_error(resp, status, error_type)
    _assert_request_id(resp)
    return error


async def _post(
    client: AsyncClient, headers: dict[str, str], body: dict[str, Any] | None = None
) -> httpx.Response:
    return await client.post(ENDPOINT, json=body or VALID_REQUEST, headers=headers)


# --- success ---------------------------------------------------------------------


async def test_success_returns_openai_completion(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(200, json=UPSTREAM_COMPLETION)

    resp = await _post(client, auth_headers)

    assert resp.status_code == 200
    body = resp.json()
    parsed = ChatCompletionResponse.model_validate(body)
    assert parsed.usage is not None
    assert parsed.usage.total_tokens == 4
    assert body["model"] == ALIAS
    assert resp.headers["X-Gateway-Deployment"] == PRIMARY_DEPLOYMENT
    _assert_request_id(resp)


async def test_upstream_receives_only_supported_fields(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(200, json=UPSTREAM_COMPLETION)
    request = {
        **VALID_REQUEST,
        "temperature": 0.3,
        "max_tokens": 50,
        "foo": 1,
        "models": ["vendor-b/model-2"],
        "route": "x",
    }

    resp = await _post(client, auth_headers, request)

    assert resp.status_code == 200
    sent = json.loads(upstream.calls.last.request.content)
    assert sent["model"] == PRIMARY_MODEL_ID
    assert sent["messages"] == MESSAGES
    assert sent["temperature"] == 0.3
    assert sent["max_tokens"] == 50
    assert not {"foo", "models", "route"} & set(sent)


# --- validation (upstream never called) ------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "param"),
    [
        ({"model": None}, "model"),
        ({"messages": []}, "messages"),
        ({"temperature": 3}, "temperature"),
        ({"max_tokens": 0}, "max_tokens"),
        ({"messages": [{"role": "robot", "content": "hi"}]}, "messages.0.role"),
    ],
    ids=["missing-model", "empty-messages", "temperature-3", "max-tokens-0", "invalid-role"],
)
async def test_invalid_request_returns_400_with_param(
    client: AsyncClient,
    auth_headers: dict[str, str],
    upstream: respx.Route,
    overrides: dict[str, Any],
    param: str,
) -> None:
    body = {**VALID_REQUEST, **overrides}
    body = {key: value for key, value in body.items() if value is not None}

    resp = await _post(client, auth_headers, body)

    error = _assert_error(resp, 400, "invalid_request_error")
    assert error["param"] == param
    assert not upstream.called


async def test_unknown_model_returns_404(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    resp = await _post(client, auth_headers, {**VALID_REQUEST, "model": "nope"})

    error = _assert_error(resp, 404, "invalid_request_error")
    assert error["code"] == "model_not_found"
    assert error["param"] == "model"
    assert not upstream.called


async def test_missing_api_key_returns_401(client: AsyncClient, upstream: respx.Route) -> None:
    resp = await _post(client, {})

    _assert_error(resp, 401, "invalid_request_error")
    assert not upstream.called


def _sse_upstream_body() -> bytes:
    chunks = [
        {
            "id": "c1",
            "object": "chat.completion.chunk",
            "created": 1_700_000_000,
            "model": PRIMARY_MODEL_ID,
            "choices": [{"index": 0, "delta": {"content": "hi"}, "finish_reason": None}],
        },
        {
            "id": "c1",
            "object": "chat.completion.chunk",
            "created": 1_700_000_000,
            "model": PRIMARY_MODEL_ID,
            "choices": [],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
        },
    ]
    lines = [f"data: {json.dumps(chunk)}\n" for chunk in chunks]
    return "\n".join([*lines, "data: [DONE]\n", ""]).encode()


async def test_stream_true_returns_sse_with_headers(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(
        200, content=_sse_upstream_body(), headers={"Content-Type": "text/event-stream"}
    )

    resp = await _post(client, auth_headers, {**VALID_REQUEST, "stream": True})

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["Cache-Control"] == "no-cache"
    assert resp.headers["X-Accel-Buffering"] == "no"
    assert resp.headers["X-Gateway-Deployment"] == PRIMARY_DEPLOYMENT
    assert resp.headers["X-Gateway-Attempts"] == "1"
    _assert_request_id(resp)
    events = [line for line in resp.text.split("\n\n") if line]
    assert events[-1] == "data: [DONE]"
    first = json.loads(events[0].removeprefix("data: "))
    assert first["model"] == ALIAS
    sent = json.loads(upstream.calls.last.request.content)
    assert sent["stream"] is True
    assert sent["stream_options"] == {"include_usage": True}


async def test_stream_routing_failure_is_json_error(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(400, json=_upstream_error(f"bad {PRIMARY_MODEL_ID}"))

    resp = await _post(client, auth_headers, {**VALID_REQUEST, "stream": True})

    error = _assert_error(resp, 400, "invalid_request_error")
    assert PRIMARY_MODEL_ID not in str(error["message"])
    assert resp.headers["X-Gateway-Attempts"] == "1"


# --- upstream errors -------------------------------------------------------------


async def test_upstream_400_passes_message_through(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(400, json=_upstream_error("messages: too long"))

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 400, "invalid_request_error")
    assert error["message"] == "messages: too long"


async def test_upstream_400_message_hides_model_id_behind_alias(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(
        400, json=_upstream_error(f"{PRIMARY_MODEL_ID} does not support max_tokens > 100")
    )

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 400, "invalid_request_error")
    assert error["message"] == f"{ALIAS} does not support max_tokens > 100"


async def test_upstream_401_becomes_502_auth_error(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(401, json=_upstream_error("Incorrect API key provided."))

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 502, "server_error")
    assert error["code"] == "upstream_auth_error"
    message = str(error["message"]).lower()
    assert "api key" not in message
    assert "incorrect" not in message


async def test_upstream_402_becomes_502_insufficient_credits(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(402, json=_upstream_error("Insufficient credits"))

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 502, "server_error")
    assert error["code"] == "upstream_insufficient_credits"


async def test_upstream_429_returns_429(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(429, json=_upstream_error("Too many requests"))

    resp = await _post(client, auth_headers)

    _assert_error(resp, 429, "rate_limit_error")


async def test_upstream_500_becomes_502(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(500, text="Internal Server Error")

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 502, "server_error")
    assert error["code"] == "upstream_error"


async def test_upstream_503_returns_503(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(503, text="Service Unavailable")

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 503, "server_error")
    assert error["code"] == "upstream_unavailable"


async def test_upstream_timeout_returns_504(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.side_effect = httpx.ReadTimeout("timed out")

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 504, "server_error")
    assert error["code"] == "upstream_timeout"


async def test_upstream_connect_error_returns_502(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.side_effect = httpx.ConnectError("connection refused")

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 502, "server_error")
    assert error["code"] == "upstream_connection_error"


async def test_malformed_upstream_body_returns_502(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(200, json={"foo": "bar"})

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 502, "server_error")
    assert error["code"] == "upstream_error"
    assert error["message"] == "Malformed response from upstream"


# --- missing upstream key --------------------------------------------------------


@pytest_asyncio.fixture
async def keyless_app(app: FastAPI, test_settings: Settings) -> FastAPI:
    """Rewire the test app to providers built with an empty KodikRouter key.

    The `app` fixture closes whatever registry is on app.state at teardown.
    """
    keyless = test_settings.model_copy(update={"kodikrouter_api_key": SecretStr("")})
    await app.state.providers.aclose_all()
    app.state.providers = build_registry(keyless)
    app.state.router = Router(app.state.catalog, app.state.providers)
    return app


@pytest.mark.usefixtures("keyless_app")
async def test_missing_upstream_key_is_auth_error_without_fallback(
    client: AsyncClient, auth_headers: dict[str, str], upstream: respx.Route
) -> None:
    upstream.respond(200, json=UPSTREAM_COMPLETION)

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 502, "server_error")
    assert error["code"] == "upstream_auth_error"
    assert resp.headers["X-Gateway-Attempts"] == "1"
    assert not upstream.called
