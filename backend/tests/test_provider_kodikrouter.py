"""Tests for OpenAICompatibleProvider against a mocked KodikRouter (respx; never the real API)."""

import copy
import json
from collections.abc import AsyncIterator, Iterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx

from app.providers import ProviderError
from app.providers.openai_compat import OpenAICompatibleProvider
from tests.conftest import TEST_UPSTREAM_BASE_URL, TEST_UPSTREAM_KEY

CHAT_URL = f"{TEST_UPSTREAM_BASE_URL}/chat/completions"
UPSTREAM_MODEL = "openai/gpt-4o-mini"
PAYLOAD: dict[str, Any] = {
    "model": "test-chat",
    "messages": [{"role": "user", "content": "hi"}],
    "temperature": 0.2,
    "models": ["a", "b"],
    "route": "fallback",
}
COMPLETION = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "choices": [{"index": 0, "message": {"role": "assistant", "content": "hello"}}],
}


@pytest_asyncio.fixture
async def provider() -> AsyncIterator[OpenAICompatibleProvider]:
    upstream = OpenAICompatibleProvider(
        name="kodikrouter",
        base_url=TEST_UPSTREAM_BASE_URL,
        api_key=TEST_UPSTREAM_KEY,
        connect_timeout=1.0,
        read_timeout=1.0,
    )
    yield upstream
    await upstream.aclose()


@pytest.fixture
def mock_api() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


def _openai_error(message: str) -> dict[str, Any]:
    return {"error": {"message": message, "type": "invalid_request_error", "code": None}}


def _sent_json(route: respx.Route) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(route.calls.last.request.content)
    return body


async def _chat_error(provider: OpenAICompatibleProvider) -> ProviderError:
    with pytest.raises(ProviderError) as exc_info:
        await provider.chat(UPSTREAM_MODEL, PAYLOAD)
    return exc_info.value


# --- chat -------------------------------------------------------------------------------


async def test_chat_success_sends_normalized_request(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    route = mock_api.post(CHAT_URL).mock(return_value=httpx.Response(200, json=COMPLETION))
    payload = {**copy.deepcopy(PAYLOAD), "stream": True}
    original = copy.deepcopy(payload)

    result = await provider.chat(UPSTREAM_MODEL, payload)

    assert result == COMPLETION
    request = route.calls.last.request
    assert request.headers["Authorization"] == f"Bearer {TEST_UPSTREAM_KEY}"
    sent = _sent_json(route)
    assert sent["model"] == UPSTREAM_MODEL
    assert sent["stream"] is False
    assert "models" not in sent
    assert "route" not in sent
    assert sent["messages"] == PAYLOAD["messages"]
    assert payload == original


@pytest.mark.parametrize("status", [429, 502, 503, 504])
async def test_chat_retryable_statuses(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter, status: int
) -> None:
    mock_api.post(CHAT_URL).mock(return_value=httpx.Response(status, json=_openai_error("busy")))

    error = await _chat_error(provider)

    assert error.retryable is True
    assert error.kind == "http"
    assert error.status_code == status
    assert error.provider == "kodikrouter"


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 500])
async def test_chat_non_retryable_statuses(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter, status: int
) -> None:
    message = f"upstream said no ({status})"
    mock_api.post(CHAT_URL).mock(return_value=httpx.Response(status, json=_openai_error(message)))

    error = await _chat_error(provider)

    assert error.retryable is False
    assert error.kind == "http"
    assert error.status_code == status
    assert error.message == message


async def test_chat_plain_text_error_body_is_truncated(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    text = "x" * 600
    mock_api.post(CHAT_URL).mock(return_value=httpx.Response(502, text=text))

    error = await _chat_error(provider)

    assert error.message == text[:500]


async def test_chat_read_timeout(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    mock_api.post(CHAT_URL).mock(side_effect=httpx.ReadTimeout("timed out"))

    error = await _chat_error(provider)

    assert error.kind == "timeout"
    assert error.retryable is True
    assert error.status_code is None


async def test_chat_connect_error(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    mock_api.post(CHAT_URL).mock(side_effect=httpx.ConnectError("refused"))

    error = await _chat_error(provider)

    assert error.kind == "connection"
    assert error.retryable is True
    assert error.status_code is None


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json=_openai_error("bad key")),
        httpx.Response(503, text="unavailable"),
        httpx.ReadTimeout("timed out"),
        httpx.ConnectError("refused"),
    ],
)
async def test_chat_error_never_contains_api_key(
    provider: OpenAICompatibleProvider,
    mock_api: respx.MockRouter,
    response: httpx.Response | Exception,
) -> None:
    if isinstance(response, httpx.Response):
        mock_api.post(CHAT_URL).mock(return_value=response)
    else:
        mock_api.post(CHAT_URL).mock(side_effect=response)

    error = await _chat_error(provider)

    assert TEST_UPSTREAM_KEY not in str(error)
    assert TEST_UPSTREAM_KEY not in error.message


# --- stream -----------------------------------------------------------------------------


def _sse_body(chunks: list[dict[str, Any]]) -> bytes:
    lines = [": keep-alive", ""]
    for chunk in chunks:
        lines += [f"data: {json.dumps(chunk)}", ""]
    lines += ["data: [DONE]", ""]
    return "\n".join(lines).encode()


async def test_stream_yields_chunks_in_order(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    chunks = [{"id": "c", "choices": [{"delta": {"content": t}}]} for t in ("a", "b", "c")]
    route = mock_api.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200, content=_sse_body(chunks), headers={"Content-Type": "text/event-stream"}
        )
    )

    async with provider.stream(UPSTREAM_MODEL, PAYLOAD) as stream:
        received = [chunk async for chunk in stream]

    assert received == chunks
    sent = _sent_json(route)
    assert sent["stream"] is True
    assert sent["model"] == UPSTREAM_MODEL
    assert "models" not in sent and "route" not in sent


@pytest.mark.parametrize(("status", "retryable"), [(503, True), (400, False)])
async def test_stream_error_on_open_raises_before_any_chunk(
    provider: OpenAICompatibleProvider,
    mock_api: respx.MockRouter,
    status: int,
    retryable: bool,
) -> None:
    mock_api.post(CHAT_URL).mock(return_value=httpx.Response(status, json=_openai_error("nope")))
    received: list[dict[str, Any]] = []

    with pytest.raises(ProviderError) as exc_info:
        async with provider.stream(UPSTREAM_MODEL, PAYLOAD) as stream:
            received.extend([chunk async for chunk in stream])

    assert received == []
    assert exc_info.value.status_code == status
    assert exc_info.value.retryable is retryable
    assert exc_info.value.message == "nope"


# --- malformed upstream output ------------------------------------------------------------


def _assert_non_retryable_bad_gateway(error: ProviderError, message: str) -> None:
    assert error.kind == "http"
    assert error.status_code == 502
    assert error.retryable is False
    assert error.message == message


async def test_chat_plain_text_success_body_is_bad_gateway(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    mock_api.post(CHAT_URL).mock(return_value=httpx.Response(200, text="not json at all"))

    error = await _chat_error(provider)

    _assert_non_retryable_bad_gateway(error, "Malformed JSON from upstream")


async def test_stream_invalid_json_chunk_is_bad_gateway(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    good = {"id": "c", "choices": [{"delta": {"content": "a"}}]}
    body = f"data: {json.dumps(good)}\n\ndata: {{broken\n\n".encode()
    mock_api.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200, content=body, headers={"Content-Type": "text/event-stream"}
        )
    )
    received: list[dict[str, Any]] = []

    with pytest.raises(ProviderError) as exc_info:
        async with provider.stream(UPSTREAM_MODEL, PAYLOAD) as stream:
            async for chunk in stream:
                received.append(chunk)

    assert received == [good]
    _assert_non_retryable_bad_gateway(exc_info.value, "Malformed stream chunk from upstream")


async def test_chat_decoding_error_is_non_retryable_bad_gateway(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    mock_api.post(CHAT_URL).mock(side_effect=httpx.DecodingError("bad gzip"))

    error = await _chat_error(provider)

    _assert_non_retryable_bad_gateway(error, "upstream HTTP error: DecodingError")


async def test_stream_caller_exception_is_not_mapped(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    mock_api.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200, content=_sse_body([]), headers={"Content-Type": "text/event-stream"}
        )
    )

    with pytest.raises(httpx.ConnectError):
        async with provider.stream(UPSTREAM_MODEL, PAYLOAD):
            raise httpx.ConnectError("raised by caller, not upstream")


class _TrackedStream(httpx.AsyncByteStream):
    """Response body that records whether it was closed."""

    def __init__(self, body: bytes) -> None:
        self._body = body
        self.close_calls = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield self._body

    async def aclose(self) -> None:
        self.close_calls += 1


async def test_open_stream_returns_chunks(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    chunks = [{"id": "c", "choices": [{"delta": {"content": t}}]} for t in ("a", "b")]
    route = mock_api.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200, content=_sse_body(chunks), headers={"Content-Type": "text/event-stream"}
        )
    )

    upstream = await provider.open_stream(UPSTREAM_MODEL, PAYLOAD)
    try:
        received = [chunk async for chunk in upstream.chunks]
    finally:
        await upstream.aclose()

    assert received == chunks
    sent = _sent_json(route)
    assert sent["stream"] is True
    assert sent["model"] == UPSTREAM_MODEL
    assert "models" not in sent and "route" not in sent


@pytest.mark.parametrize(("status", "retryable"), [(503, True), (400, False)])
async def test_open_stream_non_2xx_raises_and_closes_response(
    provider: OpenAICompatibleProvider,
    mock_api: respx.MockRouter,
    status: int,
    retryable: bool,
) -> None:
    body = _TrackedStream(json.dumps(_openai_error("nope")).encode())
    mock_api.post(CHAT_URL).mock(return_value=httpx.Response(status, stream=body))

    with pytest.raises(ProviderError) as exc_info:
        await provider.open_stream(UPSTREAM_MODEL, PAYLOAD)

    assert exc_info.value.status_code == status
    assert exc_info.value.retryable is retryable
    assert exc_info.value.message == "nope"
    assert body.close_calls >= 1


async def test_open_stream_aclose_closes_response_and_is_idempotent(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    body = _TrackedStream(_sse_body([{"id": "c"}]))
    mock_api.post(CHAT_URL).mock(
        return_value=httpx.Response(200, stream=body, headers={"Content-Type": "text/event-stream"})
    )

    upstream = await provider.open_stream(UPSTREAM_MODEL, PAYLOAD)
    assert body.close_calls == 0

    await upstream.aclose()
    await upstream.aclose()

    assert body.close_calls == 1


async def test_open_stream_with_empty_api_key_fails_without_request(
    keyless_provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    route = mock_api.post(CHAT_URL)

    with pytest.raises(ProviderError) as exc_info:
        await keyless_provider.open_stream(UPSTREAM_MODEL, PAYLOAD)

    _assert_missing_key_error(exc_info.value)
    assert route.call_count == 0


# --- invalid outgoing request ---------------------------------------------------------------


@pytest_asyncio.fixture
async def keyless_provider() -> AsyncIterator[OpenAICompatibleProvider]:
    upstream = OpenAICompatibleProvider(
        name="kodikrouter",
        base_url=TEST_UPSTREAM_BASE_URL,
        api_key="",
        connect_timeout=1.0,
        read_timeout=1.0,
    )
    yield upstream
    await upstream.aclose()


def _assert_missing_key_error(error: ProviderError) -> None:
    assert error.kind == "http"
    assert error.status_code == 401
    assert error.retryable is False
    assert error.message == "Upstream API key is not configured"


async def test_chat_with_empty_api_key_fails_without_request(
    keyless_provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    route = mock_api.post(CHAT_URL).mock(return_value=httpx.Response(200, json=COMPLETION))

    error = await _chat_error(keyless_provider)

    _assert_missing_key_error(error)
    assert not route.called
    assert not mock_api.calls


async def test_stream_with_empty_api_key_fails_without_request(
    keyless_provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    route = mock_api.post(CHAT_URL).mock(
        return_value=httpx.Response(
            200, content=_sse_body([]), headers={"Content-Type": "text/event-stream"}
        )
    )

    with pytest.raises(ProviderError) as exc_info:
        async with keyless_provider.stream(UPSTREAM_MODEL, PAYLOAD):
            pass

    _assert_missing_key_error(exc_info.value)
    assert not route.called
    assert not mock_api.calls


async def test_chat_local_protocol_error_is_non_retryable_bad_gateway(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    mock_api.post(CHAT_URL).mock(side_effect=httpx.LocalProtocolError("Illegal header value"))

    error = await _chat_error(provider)

    _assert_non_retryable_bad_gateway(error, "Invalid upstream request")


async def test_stream_local_protocol_error_is_non_retryable_bad_gateway(
    provider: OpenAICompatibleProvider, mock_api: respx.MockRouter
) -> None:
    mock_api.post(CHAT_URL).mock(side_effect=httpx.LocalProtocolError("Illegal header value"))

    with pytest.raises(ProviderError) as exc_info:
        async with provider.stream(UPSTREAM_MODEL, PAYLOAD):
            pass

    _assert_non_retryable_bad_gateway(exc_info.value, "Invalid upstream request")
