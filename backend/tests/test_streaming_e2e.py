"""End-to-end stream=true matrix through POST /v1/chat/completions (upstream mocked)."""

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.fakes import make_stream
from tests.helpers import CreateApiKey, assert_openai_error, parse_sse
from tests.test_streaming_usage import (
    ALIAS,
    INCLUDE_USAGE,
    PRIMARY,
    SECONDARY,
    TERTIARY,
    _attempts,
    _only_row,
    _post,
)
from tests.upstream import UPSTREAM_CHAT_URL, mock_chat_upstream, sse_response

TEXTS = ["Hel", "lo ", "world"]
UPSTREAM_ONLY = ("provider", "openrouter_metadata", "native_finish_reason", "cost")


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


def _ok_stream() -> httpx.Response:
    return sse_response(make_stream(TEXTS, usage=(11, 7)))


def _error_event(code: int) -> dict[str, Any]:
    return {"error": {"code": code, "message": f"upstream said {code}"}}


def _stream_events(resp: httpx.Response, deployment: str, attempts: int) -> list[dict[str, Any]]:
    """Check status, headers and SSE framing of a stream; return the events before [DONE]."""
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["Cache-Control"] == "no-cache"
    assert resp.headers["X-Accel-Buffering"] == "no"
    assert resp.headers["X-Gateway-Deployment"] == deployment
    assert resp.headers["X-Gateway-Attempts"] == str(attempts)
    assert uuid.UUID(resp.headers["X-Request-Id"]).version == 4
    events, done_seen, after_done = parse_sse(resp.text)
    assert done_seen and not after_done
    return events


def _stream_chunks(resp: httpx.Response, deployment: str, attempts: int) -> list[dict[str, Any]]:
    """The chunks of a successful stream."""
    chunks = _stream_events(resp, deployment, attempts)
    assert {chunk["model"] for chunk in chunks} == {ALIAS}
    return chunks


def _interrupted_stream(resp: httpx.Response) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The chunks and the error of a stream the primary failed: one error event, last."""
    *chunks, last = _stream_events(resp, "test-chat.primary", attempts=1)
    assert {chunk["model"] for chunk in chunks} == {ALIAS}
    assert set(last) == {"error"}
    assert set(last["error"]) == {"message", "type", "param", "code"}
    assert last["error"]["param"] is None
    assert last["error"]["message"].startswith("The upstream failed mid-stream: ")
    return chunks, last["error"]


def _content(chunks: list[dict[str, Any]]) -> str:
    return "".join(str(c["delta"].get("content", "")) for chunk in chunks for c in chunk["choices"])


@pytest.mark.parametrize("include_usage", [False, True])
async def test_a1_stream_is_well_formed_and_sanitized(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    include_usage: bool,
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: _ok_stream()})

    resp = await _post(client, auth_headers, extra=INCLUDE_USAGE if include_usage else None)

    chunks = _stream_chunks(resp, "test-chat.primary", attempts=1)
    assert _content(chunks) == "".join(TEXTS)
    assert not any(key in resp.text for key in UPSTREAM_ONLY)
    row = await _only_row(db_session, resp)
    assert (row.status_code, row.error_type) == (200, None)


@pytest.mark.parametrize(
    "primary",
    [
        pytest.param(httpx.Response(503), id="a2-503-on-open"),
        pytest.param(sse_response([_error_event(503)]), id="a5-error-event-503"),
    ],
)
async def test_retryable_failure_is_served_by_secondary(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    primary: httpx.Response,
) -> None:
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: primary, SECONDARY: _ok_stream()})

    resp = await _post(client, auth_headers)

    chunks = _stream_chunks(resp, "test-chat.secondary", attempts=2)
    assert _content(chunks) == "".join(TEXTS)
    assert (upstream.calls_for(PRIMARY), upstream.calls_for(SECONDARY)) == (1, 1)
    row = await _only_row(db_session, resp)
    assert (row.status_code, row.final_deployment) == (200, "test-chat.secondary")
    assert await _attempts(db_session) == [
        ("test-chat.primary", 503),
        ("test-chat.secondary", 200),
    ]


@pytest.mark.parametrize(
    ("outcomes", "status", "error_type", "code"),
    [
        pytest.param(
            {PRIMARY: sse_response([_error_event(400)])},
            400,
            "invalid_request_error",
            None,
            id="a6-error-event-400",
        ),
        pytest.param(
            {PRIMARY: httpx.Response(401)},
            502,
            "server_error",
            "upstream_auth_error",
            id="a7-401-on-open",
        ),
        pytest.param(
            {
                PRIMARY: httpx.Response(503),
                SECONDARY: httpx.Response(502),
                TERTIARY: httpx.Response(504),
            },
            504,
            "server_error",
            "upstream_timeout",
            id="a11-503-502-504",
        ),
    ],
)
async def test_routing_failure_is_a_json_error_not_sse(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    outcomes: dict[str, httpx.Response],
    status: int,
    error_type: str,
    code: str | None,
) -> None:
    upstream = mock_chat_upstream(respx_mock, outcomes)

    resp = await _post(client, auth_headers)

    assert assert_openai_error(resp, status, error_type)["code"] == code
    assert resp.headers["content-type"].startswith("application/json")
    assert resp.headers["X-Gateway-Attempts"] == str(len(outcomes))
    assert [payload["model"] for payload in upstream.payloads] == list(outcomes)
    row = await _only_row(db_session, resp)
    assert (row.status_code, row.final_deployment) == (status, None)


async def test_c4_usage_is_absent_when_not_requested(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: _ok_stream()})

    resp = await _post(client, auth_headers)

    chunks = _stream_chunks(resp, "test-chat.primary", attempts=1)
    assert '"usage"' not in resp.text
    # The usage chunk's choices are still relayed: every upstream chunk arrives.
    assert len(chunks) == len(TEXTS) + 2
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    row = await _only_row(db_session, resp)
    assert (row.input_tokens, row.output_tokens) == (11, 7)


async def test_c4_usage_is_sent_once_and_stripped_when_requested(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: _ok_stream()})

    resp = await _post(client, auth_headers, extra=INCLUDE_USAGE)

    chunks = _stream_chunks(resp, "test-chat.primary", attempts=1)
    # The upstream's chunk with choices and usage arrives as two.
    assert len(chunks) == len(TEXTS) + 3
    [usage_chunk] = [chunk for chunk in chunks if "usage" in chunk]
    assert usage_chunk is chunks[-1]
    assert usage_chunk["choices"] == []
    assert chunks[-2]["choices"][0]["finish_reason"] == "stop"
    usage = usage_chunk["usage"]
    assert (usage["prompt_tokens"], usage["completion_tokens"], usage["total_tokens"]) == (
        11,
        7,
        18,
    )
    assert not {"cost", "cost_details", "is_byok"} & set(usage)
    await _only_row(db_session, resp)


def _content_then_error(usage: tuple[int, int] | None = None) -> httpx.Response:
    """Content deltas, optionally followed by usage, then an upstream 502 error."""
    chunks = make_stream(TEXTS, usage=usage)
    if usage is None:
        chunks = chunks[: len(TEXTS)]  # no finish chunk
    return sse_response([*chunks, _error_event(502)])


async def test_b1_mid_stream_error_sends_one_error_event_and_does_not_fall_back(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    upstream = mock_chat_upstream(
        respx_mock, {PRIMARY: _content_then_error(), SECONDARY: _ok_stream()}
    )

    resp = await _post(client, auth_headers)

    chunks, error = _interrupted_stream(resp)
    assert _content(chunks) == "".join(TEXTS)
    assert len(chunks) == len(TEXTS)
    assert (error["code"], error["type"]) == ("upstream_stream_error", "server_error")
    assert (upstream.calls_for(PRIMARY), len(upstream.payloads)) == (1, 1)
    row = await _only_row(db_session, resp)
    assert (row.status_code, row.error_type) == (200, "stream_interrupted")
    assert row.usage_estimated is True
    assert row.input_tokens > 0 and row.output_tokens > 0
    assert row.cost > 0


async def test_b2_upstream_usage_before_the_error_is_billed(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: _content_then_error(usage=(1000, 500))})

    resp = await _post(client, auth_headers)

    _, error = _interrupted_stream(resp)
    assert error["code"] == "upstream_stream_error"
    row = await _only_row(db_session, resp)
    assert (row.error_type, row.usage_estimated) == ("stream_interrupted", False)
    assert (row.input_tokens, row.output_tokens) == (1000, 500)
    assert row.cost == Decimal("0.00200000")


class _TimesOutAfterContent(httpx.AsyncByteStream):
    """An upstream body that sends content and then hits the read timeout."""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield sse_response(make_stream(TEXTS)[: len(TEXTS)], done=False).content
        raise httpx.ReadTimeout("scripted read timeout")


async def test_b3_read_timeout_after_content_is_reported_as_upstream_timeout(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    headers = {"Content-Type": "text/event-stream"}
    route = respx_mock.post(UPSTREAM_CHAT_URL).mock(
        return_value=httpx.Response(200, headers=headers, stream=_TimesOutAfterContent())
    )

    resp = await _post(client, auth_headers)

    chunks, error = _interrupted_stream(resp)
    assert _content(chunks) == "".join(TEXTS)
    assert (error["code"], error["type"]) == ("upstream_timeout", "server_error")
    assert route.call_count == 1
    row = await _only_row(db_session, resp)
    assert (row.error_type, row.usage_estimated) == ("stream_interrupted", True)


async def test_b4_truncated_stream_is_reported(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    truncated = sse_response(make_stream(TEXTS)[: len(TEXTS)], done=False)
    mock_chat_upstream(respx_mock, {PRIMARY: truncated})

    resp = await _post(client, auth_headers)

    chunks, error = _interrupted_stream(resp)
    assert _content(chunks) == "".join(TEXTS)
    assert error["code"] == "upstream_stream_truncated"
    row = await _only_row(db_session, resp)
    assert row.error_type == "stream_interrupted"


async def test_b5_finish_reason_without_done_is_a_completed_stream(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: sse_response(make_stream(TEXTS), done=False)})

    resp = await _post(client, auth_headers)

    chunks = _stream_chunks(resp, "test-chat.primary", attempts=1)  # no error event
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    row = await _only_row(db_session, resp)
    assert (row.error_type, row.usage_estimated) == (None, False)


async def test_b6_error_message_names_the_alias_not_the_upstream_model(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    failure = {"error": {"code": 502, "message": f"{PRIMARY} is overloaded"}}
    stream = sse_response([*make_stream(TEXTS)[:1], failure])
    mock_chat_upstream(respx_mock, {PRIMARY: stream})

    resp = await _post(client, auth_headers)

    _, error = _interrupted_stream(resp)
    assert error["message"] == f"The upstream failed mid-stream: {ALIAS} is overloaded"
    assert PRIMARY not in resp.text
    await _only_row(db_session, resp)


@pytest.mark.parametrize(
    ("body", "done_seen", "after_done"),
    [
        ('data: {"a": 1}\n\ndata: [DONE]\n\n', True, False),
        ('data: {"a": 1}\n\n', False, False),
        ('data: {"a": 1}\n\ndata: [DONE]\n\ndata: {"b": 2}\n\n', True, True),
    ],
)
def test_parse_sse_reports_done_and_trailing_events(
    body: str, done_seen: bool, after_done: bool
) -> None:
    assert parse_sse(body) == ([{"a": 1}], done_seen, after_done)


@pytest.mark.parametrize(
    "body",
    ['data: {"a": 1}\n', "event: x\n\n", 'data: {"a":\n1}\n\n'],
    ids=["unterminated", "not-data", "multi-line"],
)
def test_parse_sse_rejects_malformed_events(body: str) -> None:
    with pytest.raises(AssertionError):
        parse_sse(body)
