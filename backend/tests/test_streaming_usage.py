"""Usage recording for stream=true requests: exactly one requests row, however they end."""

import json
import logging
import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import RequestAttempt, RequestLog
from tests.helpers import CreateApiKey, assert_openai_error
from tests.upstream import mock_chat_upstream, sample_stream_chunks, sse_response

ENDPOINT = "/v1/chat/completions"
ALIAS = "test-chat"
PRIMARY = "vendor-a/model-1"
SECONDARY = "vendor-b/model-2"
TERTIARY = "vendor-c/model-3"
INCLUDE_USAGE: dict[str, Any] = {"stream_options": {"include_usage": True}}


def _chunks_with_usage(prompt: int = 1000, completion: int = 500) -> list[dict[str, Any]]:
    """Real KodikRouter chunks; the final one carries both ``choices`` and ``usage``."""
    content, finish, final = sample_stream_chunks()
    final["usage"] |= {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
    }
    return [content, finish, final]


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


async def _post(
    client: AsyncClient,
    headers: dict[str, str],
    model: str = ALIAS,
    extra: dict[str, Any] | None = None,
) -> httpx.Response:
    """Send a streaming request; ``client.post`` reads the whole response."""
    body = {"model": model, "messages": [{"role": "user", "content": "hi"}], "stream": True}
    return await client.post(ENDPOINT, json={**body, **(extra or {})}, headers=headers)


def _client_chunks(resp: httpx.Response) -> list[dict[str, Any]]:
    assert resp.status_code == 200
    events = [event for event in resp.text.split("\n\n") if event]
    assert events[-1] == "data: [DONE]"
    return [json.loads(event.removeprefix("data: ")) for event in events[:-1]]


async def _only_row(db_session: AsyncSession, resp: httpx.Response) -> RequestLog:
    """The single requests row, which must belong to ``resp``."""
    rows = (await db_session.scalars(select(RequestLog))).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.id == uuid.UUID(resp.headers["X-Request-Id"])
    assert row.stream is True
    assert row.cancelled is False
    assert row.latency_ms >= 0
    return row


async def _attempts(db_session: AsyncSession) -> list[tuple[str, int | None]]:
    """``(deployment, status_code)`` per attempt row."""
    stmt = select(RequestAttempt).order_by(RequestAttempt.attempt_no)
    return [(a.deployment, a.status_code) for a in (await db_session.scalars(stmt)).all()]


def _assert_usage(row: RequestLog, tokens: tuple[int, int], cost: str) -> None:
    assert (row.input_tokens, row.output_tokens) == tokens
    assert row.cost == Decimal(cost)


def _assert_streamed(row: RequestLog, deployment: str) -> None:
    assert row.status_code == 200
    assert row.final_deployment == deployment
    assert isinstance(row.ttft_ms, int)
    assert 0 <= row.ttft_ms <= row.latency_ms


@pytest.mark.parametrize("include_usage", [False, True])
async def test_completed_stream_is_recorded(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    include_usage: bool,
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: sse_response(_chunks_with_usage())})

    resp = await _post(client, auth_headers, extra=INCLUDE_USAGE if include_usage else None)

    seen = [chunk["usage"]["total_tokens"] for chunk in _client_chunks(resp) if "usage" in chunk]
    assert seen == ([1500] if include_usage else [])
    row = await _only_row(db_session, resp)
    _assert_streamed(row, "test-chat.primary")
    _assert_usage(row, (1000, 500), "0.00200000")
    assert row.error_type is None
    assert await _attempts(db_session) == [("test-chat.primary", 200)]


async def test_fallback_is_priced_with_serving_deployment(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    mock_chat_upstream(
        respx_mock,
        {PRIMARY: httpx.Response(503), SECONDARY: sse_response(_chunks_with_usage())},
    )

    resp = await _post(client, auth_headers)

    _client_chunks(resp)
    row = await _only_row(db_session, resp)
    _assert_streamed(row, "test-chat.secondary")
    _assert_usage(row, (1000, 500), "0.00125000")
    assert row.error_type is None
    assert await _attempts(db_session) == [
        ("test-chat.primary", 503),
        ("test-chat.secondary", 200),
    ]


async def test_stream_without_usage_is_recorded_as_zero(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    content, finish, _ = sample_stream_chunks()
    mock_chat_upstream(respx_mock, {PRIMARY: sse_response([content, finish])})

    resp = await _post(client, auth_headers)

    _client_chunks(resp)
    row = await _only_row(db_session, resp)
    _assert_streamed(row, "test-chat.primary")
    _assert_usage(row, (0, 0), "0")
    assert row.error_type is None


async def test_failure_of_all_deployments_is_recorded(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    mock_chat_upstream(
        respx_mock,
        {model: httpx.Response(503) for model in (PRIMARY, SECONDARY, TERTIARY)},
    )

    resp = await _post(client, auth_headers)

    error = assert_openai_error(resp, 503, "server_error")
    assert error["code"] == "upstream_unavailable"
    row = await _only_row(db_session, resp)
    assert row.status_code == 503
    assert row.error_type == "upstream_unavailable"
    assert row.error_message
    assert row.final_deployment is None
    assert row.ttft_ms is None
    _assert_usage(row, (0, 0), "0")
    assert await _attempts(db_session) == [
        ("test-chat.primary", 503),
        ("test-chat.secondary", 503),
        ("test-chat.tertiary", 503),
    ]


async def test_unknown_alias_is_recorded(
    client: AsyncClient, auth_headers: dict[str, str], db_session: AsyncSession
) -> None:
    resp = await _post(client, auth_headers, model="no-such-alias")

    assert_openai_error(resp, 404, "invalid_request_error")
    row = await _only_row(db_session, resp)
    assert row.status_code == 404
    assert row.alias == "no-such-alias"
    assert row.error_type == "model_not_found"
    assert row.final_deployment is None
    _assert_usage(row, (0, 0), "0")
    assert await _attempts(db_session) == []


@pytest.mark.parametrize(
    ("before_error", "tokens", "cost"),
    [
        (sample_stream_chunks()[:1], None, None),  # estimated
        (_chunks_with_usage(), (1000, 500), "0.00200000"),
    ],
    ids=["no-usage-yet", "usage-already-seen"],
)
async def test_mid_stream_error_is_recorded_as_interrupted(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    before_error: list[dict[str, Any]],
    tokens: tuple[int, int] | None,
    cost: str | None,
) -> None:
    error_event = {"error": {"code": 502, "message": "upstream broke"}}
    mock_chat_upstream(respx_mock, {PRIMARY: sse_response([*before_error, error_event])})

    resp = await _post(client, auth_headers)

    assert len(_client_chunks(resp)) == len(before_error) + 1  # plus the error event
    row = await _only_row(db_session, resp)
    _assert_streamed(row, "test-chat.primary")
    if tokens is None or cost is None:
        assert row.usage_estimated is True
        assert row.input_tokens > 0 and row.output_tokens > 0 and row.cost > 0
    else:
        assert row.usage_estimated is False
        _assert_usage(row, tokens, cost)
    assert row.error_type == "stream_interrupted"
    assert row.error_message == "upstream_stream_error: upstream broke"
    assert await _attempts(db_session) == [("test-chat.primary", 200)]


def _warnings(caplog: pytest.LogCaptureFixture, request_id: str) -> list[str]:
    """Messages of the stream relay's warnings about this request."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == "app.services.streaming"
        and record.levelno == logging.WARNING
        and request_id in record.getMessage()
    ]


async def test_truncated_stream_is_recorded_as_interrupted(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    content = _chunks_with_usage()[:1]  # no finish_reason, no [DONE]
    mock_chat_upstream(respx_mock, {PRIMARY: sse_response(content, done=False)})

    resp = await _post(client, auth_headers)

    assert len(_client_chunks(resp)) == 2  # content and the error event, then [DONE]
    row = await _only_row(db_session, resp)
    assert (row.status_code, row.error_type) == (200, "stream_interrupted")
    assert row.error_message == ("upstream_stream_truncated: upstream stream ended without [DONE]")
    assert len(_warnings(caplog, resp.headers["X-Request-Id"])) == 1


@pytest.mark.parametrize("length", [2, 3], ids=["finish-last", "usage-after-finish"])
async def test_finished_stream_without_done_is_recorded_as_complete(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
    length: int,
) -> None:
    chunks = _chunks_with_usage()[:length]
    mock_chat_upstream(respx_mock, {PRIMARY: sse_response(chunks, done=False)})

    resp = await _post(client, auth_headers)

    _client_chunks(resp)
    row = await _only_row(db_session, resp)
    assert (row.status_code, row.error_type, row.error_message) == (200, None, None)
    [warning] = _warnings(caplog, resp.headers["X-Request-Id"])
    assert "[DONE]" in warning


async def test_terminated_stream_logs_no_warning(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
    caplog: pytest.LogCaptureFixture,
) -> None:
    mock_chat_upstream(respx_mock, {PRIMARY: sse_response(_chunks_with_usage())})

    resp = await _post(client, auth_headers)

    _client_chunks(resp)
    row = await _only_row(db_session, resp)
    assert (row.error_type, row.error_message) == (None, None)
    assert _warnings(caplog, resp.headers["X-Request-Id"]) == []
