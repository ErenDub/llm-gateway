"""What is recorded as usage when a stream is interrupted."""

import asyncio
from typing import Any

import pytest
import respx
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.pricing import cost_for_deployment
from app.db.models import RequestLog
from app.providers import ProviderError
from app.usage.estimate import estimate_input_tokens, estimate_output_tokens
from tests.fakes import FakeStep, FakeUpstreamStream, Hang, make_stream
from tests.helpers import CreateApiKey
from tests.test_stream_chunks import (
    DEPLOYMENT,
    INTERRUPTED,
    MESSAGES,
    Relay,
    _only_row,
    api_key,
    relay,
    session_factory,
)
from tests.test_usage_recording import _only_request
from tests.upstream import mock_chat_upstream, sse_response

__all__ = ["api_key", "relay", "session_factory"]  # fixtures used by the tests below

CONTENT = make_stream(["Hel", "lo there"])[:2]
FORWARDED = "Hello there"
ERROR: dict[str, Any] = {"error": {"code": 502, "message": "upstream broke"}}


def _assert_usage(row: RequestLog, input_tokens: int, output_tokens: int, estimated: bool) -> None:
    assert (row.input_tokens, row.output_tokens) == (input_tokens, output_tokens)
    assert row.usage_estimated is estimated
    assert row.cost == cost_for_deployment(DEPLOYMENT, input_tokens, output_tokens)


def _assert_estimated(row: RequestLog, forwarded: str = FORWARDED) -> None:
    input_tokens = estimate_input_tokens(MESSAGES)
    output_tokens = estimate_output_tokens(forwarded)
    assert input_tokens > 0 and output_tokens > 0
    _assert_usage(row, input_tokens, output_tokens, estimated=True)


@pytest.mark.parametrize(
    ("failure", "recorded"),
    [
        (ERROR, "upstream_stream_error: upstream broke"),
        (ProviderError("fake", "timeout", "read timeout"), "upstream_timeout: read timeout"),
        # No code for this status, so the type stands in.
        (ProviderError("fake", "http", "slow down", 429), "rate_limit_error: slow down"),
    ],
)
async def test_interrupted_stream_without_usage_is_estimated(
    relay: Relay, db_session: AsyncSession, failure: FakeStep, recorded: str
) -> None:
    await relay.run([*CONTENT, failure])

    row = await _only_row(db_session, relay)
    _assert_estimated(row)
    assert (row.error_type, row.error_message) == (INTERRUPTED, recorded)


async def test_truncated_stream_is_estimated(
    relay: Relay, db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    never_done = property(lambda _: False, lambda _self, _value: None)
    monkeypatch.setattr(FakeUpstreamStream, "done_seen", never_done, raising=False)

    await relay.run(CONTENT)

    row = await _only_row(db_session, relay)
    _assert_estimated(row)
    assert row.error_message == "upstream_stream_truncated: upstream stream ended without [DONE]"


async def test_text_that_was_not_forwarded_is_not_counted(
    relay: Relay, db_session: AsyncSession
) -> None:
    unsent = {**make_stream([" and much more that never left"])[0], **ERROR}

    await relay.run([*CONTENT, unsent])

    _assert_estimated(await _only_row(db_session, relay))


async def test_interrupted_stream_keeps_the_upstream_usage(
    relay: Relay, db_session: AsyncSession
) -> None:
    await relay.run([*make_stream(["Hel", "lo"], usage=(31, 17)), ERROR])

    _assert_usage(await _only_row(db_session, relay), 31, 17, estimated=False)


async def test_unusable_upstream_usage_is_estimated(relay: Relay, db_session: AsyncSession) -> None:
    broken = {**make_stream(["!"])[0], "usage": {"prompt_tokens": None}}

    await relay.run([*CONTENT, broken, ERROR])

    _assert_estimated(await _only_row(db_session, relay), FORWARDED + "!")


async def test_client_leaving_on_the_error_event_still_counts_as_interrupted(
    relay: Relay, db_session: AsyncSession
) -> None:
    events = await relay.start([*CONTENT, ERROR])
    for _ in range(len(CONTENT) + 1):  # up to and including the error event
        await anext(events)

    await events.aclose()

    row = await _only_row(db_session, relay)
    _assert_estimated(row)
    assert (row.error_type, row.cancelled) == (INTERRUPTED, True)


async def test_completed_stream_without_usage_is_not_estimated(
    relay: Relay, db_session: AsyncSession
) -> None:
    await relay.run(make_stream(["Hel", "lo"]))

    row = await _only_row(db_session, relay)
    _assert_usage(row, 0, 0, estimated=False)
    assert row.error_message is None


async def test_cancelled_stream_is_estimated_from_forwarded_text(
    relay: Relay, db_session: AsyncSession
) -> None:
    hang = Hang()
    events = await relay.start([*CONTENT, hang])

    async def _consume() -> None:
        async for _ in events:
            pass

    task = asyncio.create_task(_consume())
    await hang.waiting.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    row = await _only_row(db_session, relay)
    _assert_estimated(row)
    assert (row.error_type, row.error_message, row.cancelled) == (None, None, True)


async def test_cancelled_stream_keeps_the_upstream_usage(
    relay: Relay, db_session: AsyncSession
) -> None:
    chunks = make_stream(["Hel", "lo"], usage=(31, 17))
    events = await relay.start(chunks)
    for _ in chunks:  # up to the usage chunk, short of [DONE]
        await anext(events)

    await events.aclose()

    row = await _only_row(db_session, relay)
    assert row.usage_estimated is False
    assert (row.error_type, row.cancelled) == (None, True)


async def test_endpoint_estimates_from_the_request_messages(
    client: AsyncClient,
    create_api_key: CreateApiKey,
    db_session: AsyncSession,
    respx_mock: respx.MockRouter,
) -> None:
    _, key = await create_api_key()
    mock_chat_upstream(respx_mock, {DEPLOYMENT.model_id: sse_response([*CONTENT, ERROR])})

    resp = await client.post(
        "/v1/chat/completions",
        json={"model": "test-chat", "messages": MESSAGES, "stream": True},
        headers={"Authorization": f"Bearer {key}"},
    )

    _assert_estimated(await _only_request(db_session, resp))
