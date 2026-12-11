"""End-to-end fallback tests through POST /v1/chat/completions (upstream mocked per model)."""

import json
import uuid
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import AsyncClient

from tests.helpers import CreateApiKey, assert_openai_error
from tests.upstream import Outcome, UpstreamMock, mock_chat_upstream, ok_response

ENDPOINT = "/v1/chat/completions"
ALIAS = "test-chat"
PRIMARY = "vendor-a/model-1"
SECONDARY = "vendor-b/model-2"
TERTIARY = "vendor-c/model-3"
# Client-sent routing fields that must never be forwarded upstream.
REQUEST: dict[str, Any] = {
    "model": ALIAS,
    "messages": [{"role": "user", "content": "hi"}],
    "temperature": 0.2,
    "models": ["kodikrouter/auto"],
    "route": "fallback",
}
FORBIDDEN_UPSTREAM_KEYS = ("models", "route")
FORBIDDEN_UPSTREAM_VALUE = "kodikrouter/auto"


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


async def _post(
    client: AsyncClient, headers: dict[str, str], body: dict[str, Any] | None = None
) -> httpx.Response:
    return await client.post(ENDPOINT, json=body or REQUEST, headers=headers)


def _upstream_error(status: int, message: str) -> httpx.Response:
    body = {"error": {"message": message, "type": "invalid_request_error", "code": None}}
    return httpx.Response(status, json=body)


def _assert_headers(resp: httpx.Response, attempts: int, deployment: str | None) -> None:
    assert uuid.UUID(resp.headers["X-Request-Id"]).version == 4
    assert resp.headers["X-Gateway-Attempts"] == str(attempts)
    if deployment is None:
        assert "X-Gateway-Deployment" not in resp.headers
    else:
        assert resp.headers["X-Gateway-Deployment"] == deployment


def _assert_calls(upstream: UpstreamMock, primary: int, secondary: int, tertiary: int) -> None:
    calls = (upstream.calls_for(PRIMARY), upstream.calls_for(SECONDARY))
    assert (*calls, upstream.calls_for(TERTIARY)) == (primary, secondary, tertiary)
    for payload in upstream.payloads:
        for key in FORBIDDEN_UPSTREAM_KEYS:
            assert key not in payload
        assert FORBIDDEN_UPSTREAM_VALUE not in json.dumps(payload)


def _assert_error(
    resp: httpx.Response, status: int, error_type: str, code: str | None
) -> dict[str, object]:
    error = assert_openai_error(resp, status, error_type)
    assert error["code"] == code
    return error


# --- fallback to success ---------------------------------------------------------


@pytest.mark.parametrize(
    "first_failure",
    [
        pytest.param(httpx.Response(429), id="row2-429-200"),
        pytest.param(httpx.ReadTimeout, id="row6-timeout-200"),
        pytest.param(httpx.ConnectError, id="row7-connect-error-200"),
    ],
)
async def test_single_retryable_failure_falls_back_to_secondary(
    client: AsyncClient,
    auth_headers: dict[str, str],
    respx_mock: respx.MockRouter,
    first_failure: Outcome,
) -> None:
    upstream = mock_chat_upstream(
        respx_mock, {PRIMARY: first_failure, SECONDARY: ok_response(content="hello")}
    )

    resp = await _post(client, auth_headers)

    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == ALIAS
    assert body["choices"][0]["message"]["content"] == "hello"
    _assert_headers(resp, attempts=2, deployment="test-chat.secondary")
    _assert_calls(upstream, 1, 1, 0)


async def test_row8_two_retryable_failures_fall_back_to_tertiary(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(
        respx_mock,
        {PRIMARY: httpx.Response(503), SECONDARY: httpx.Response(429), TERTIARY: ok_response()},
    )

    resp = await _post(client, auth_headers)

    assert resp.status_code == 200
    assert resp.json()["model"] == ALIAS
    _assert_headers(resp, attempts=3, deployment="test-chat.tertiary")
    _assert_calls(upstream, 1, 1, 1)


# --- errors ----------------------------------------------------------------------


async def test_row10_upstream_401_is_gateway_auth_error_without_fallback(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: _upstream_error(401, "bad key")})

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 502, "server_error", "upstream_auth_error")
    assert "bad key" not in str(error["message"])
    _assert_headers(resp, attempts=1, deployment=None)
    _assert_calls(upstream, 1, 0, 0)


async def test_row14_upstream_500_is_not_retried(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: _upstream_error(500, "boom")})

    resp = await _post(client, auth_headers)

    _assert_error(resp, 502, "server_error", "upstream_error")
    _assert_headers(resp, attempts=1, deployment=None)
    _assert_calls(upstream, 1, 0, 0)


async def test_row15_non_retryable_400_after_fallback_forwards_message_with_alias(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(
        respx_mock,
        {
            PRIMARY: httpx.Response(503),
            SECONDARY: _upstream_error(400, f"{SECONDARY} does not support temperature"),
        },
    )

    resp = await _post(client, auth_headers)

    error = _assert_error(resp, 400, "invalid_request_error", None)
    assert error["message"] == f"{ALIAS} does not support temperature"
    _assert_headers(resp, attempts=2, deployment=None)
    _assert_calls(upstream, 1, 1, 0)


async def test_row16_all_deployments_fail_with_last_error_504(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(
        respx_mock,
        {
            PRIMARY: httpx.Response(503),
            SECONDARY: httpx.Response(502),
            TERTIARY: httpx.Response(504),
        },
    )

    resp = await _post(client, auth_headers)

    _assert_error(resp, 504, "server_error", "upstream_timeout")
    _assert_headers(resp, attempts=3, deployment=None)
    _assert_calls(upstream, 1, 1, 1)


async def test_row17_plain_text_200_is_bad_gateway_without_fallback(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: httpx.Response(200, text="not json")})

    resp = await _post(client, auth_headers)

    _assert_error(resp, 502, "server_error", "upstream_error")
    _assert_headers(resp, attempts=1, deployment=None)
    _assert_calls(upstream, 1, 0, 0)


async def test_row18_local_protocol_error_is_bad_gateway_without_fallback(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: httpx.LocalProtocolError})

    resp = await _post(client, auth_headers)

    _assert_error(resp, 502, "server_error", "upstream_error")
    _assert_headers(resp, attempts=1, deployment=None)
    _assert_calls(upstream, 1, 0, 0)


@pytest.mark.respx(assert_all_called=False)
async def test_row20_unknown_alias_is_model_not_found_without_upstream_calls(
    client: AsyncClient, auth_headers: dict[str, str], respx_mock: respx.MockRouter
) -> None:
    upstream = mock_chat_upstream(respx_mock, {})

    resp = await _post(client, auth_headers, {**REQUEST, "model": "no-such-model"})

    error = _assert_error(resp, 404, "invalid_request_error", "model_not_found")
    assert error["param"] == "model"
    assert uuid.UUID(resp.headers["X-Request-Id"]).version == 4
    assert "X-Gateway-Deployment" not in resp.headers
    assert "X-Gateway-Attempts" not in resp.headers
    assert upstream.payloads == []
