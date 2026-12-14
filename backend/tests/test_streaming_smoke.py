"""Smoke tests for stream=true through POST /v1/chat/completions (upstream mocked per model)."""

import json
import uuid
from typing import Any

import httpx
import pytest_asyncio
import respx
from httpx import AsyncClient

from tests.helpers import CreateApiKey, assert_openai_error
from tests.upstream import mock_chat_upstream, sample_stream_chunks, sse_response

ENDPOINT = "/v1/chat/completions"
ALIAS = "test-chat"
PRIMARY = "vendor-a/model-1"
SECONDARY = "vendor-b/model-2"
TERTIARY = "vendor-c/model-3"
REQUEST: dict[str, Any] = {
    "model": ALIAS,
    "messages": [{"role": "user", "content": "hi"}],
    "stream": True,
}
FORBIDDEN_KEYS = ("provider", "openrouter_metadata", "native_finish_reason")


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


async def _post(
    client: AsyncClient, headers: dict[str, str], extra: dict[str, Any] | None = None
) -> httpx.Response:
    return await client.post(ENDPOINT, json={**REQUEST, **(extra or {})}, headers=headers)


def _events(resp: httpx.Response) -> list[str]:
    return [event for event in resp.text.split("\n\n") if event]


def _chunks(resp: httpx.Response) -> list[dict[str, Any]]:
    events = _events(resp)
    assert events[-1] == "data: [DONE]"
    assert all(event.startswith("data: ") for event in events)
    return [json.loads(event.removeprefix("data: ")) for event in events[:-1]]


def _assert_served_by(resp: httpx.Response, deployment: str, attempts: int) -> None:
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["X-Gateway-Deployment"] == deployment
    assert resp.headers["X-Gateway-Attempts"] == str(attempts)
    assert uuid.UUID(resp.headers["X-Request-Id"]).version == 4


async def test_stream_relays_sanitized_chunks(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: sse_response(sample_stream_chunks())})

    resp = await _post(client, auth_headers, {"stream_options": {"include_usage": True}})

    _assert_served_by(resp, "test-chat.primary", attempts=1)
    chunks = _chunks(resp)
    assert len(chunks) == 4  # the upstream's last chunk is split into choices and usage
    assert {chunk["model"] for chunk in chunks} == {ALIAS}
    assert chunks[-1]["usage"]["total_tokens"] == 18
    assert chunks[-1]["choices"] == []
    assert not any(key in resp.text for key in FORBIDDEN_KEYS)
    sent = upstream.payloads_for(PRIMARY)[0]
    assert sent["stream"] is True
    assert sent["stream_options"] == {"include_usage": True}


async def test_usage_is_hidden_unless_client_asked(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: sse_response(sample_stream_chunks())})

    resp = await _post(client, auth_headers)

    chunks = _chunks(resp)
    assert len(chunks) == 3
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    assert all("usage" not in chunk for chunk in chunks)
    # The gateway always asks upstream for usage, whatever the client sent.
    assert upstream.payloads_for(PRIMARY)[0]["stream_options"] == {"include_usage": True}


async def test_open_failure_falls_back_to_secondary(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    mock_chat_upstream(
        respx_mock,
        {PRIMARY: httpx.Response(503), SECONDARY: sse_response(sample_stream_chunks())},
    )

    resp = await _post(client, auth_headers)

    _assert_served_by(resp, "test-chat.secondary", attempts=2)
    assert len(_chunks(resp)) == 3


async def test_error_first_event_falls_back_to_secondary(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    error_event = {"error": {"code": 503, "message": "overloaded"}}
    mock_chat_upstream(
        respx_mock,
        {PRIMARY: sse_response([error_event]), SECONDARY: sse_response(sample_stream_chunks())},
    )

    resp = await _post(client, auth_headers)

    _assert_served_by(resp, "test-chat.secondary", attempts=2)
    assert len(_chunks(resp)) == 3


async def test_non_retryable_open_error_is_json_not_sse(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    body = {"error": {"message": "bad request", "type": "invalid_request_error", "code": None}}
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: httpx.Response(400, json=body)})

    resp = await _post(client, auth_headers)

    assert_openai_error(resp, 400, "invalid_request_error")
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["X-Gateway-Attempts"] == "1"
    assert upstream.calls_for(PRIMARY) == 1


async def test_all_deployments_failing_returns_json_error_with_last_status(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    mock_chat_upstream(
        respx_mock,
        {
            PRIMARY: httpx.Response(503),
            SECONDARY: httpx.Response(429),
            TERTIARY: httpx.Response(503),
        },
    )

    resp = await _post(client, auth_headers)

    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["X-Gateway-Attempts"] == "3"
    assert "error" in resp.json()
    assert resp.status_code == 503
