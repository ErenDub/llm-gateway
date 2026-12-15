"""Unit tests for stream_chunks: a fake upstream, but real usage rows in the test DB."""

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator, Sequence
from typing import Any

import anyio
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.requests import ClientDisconnect
from starlette.types import Message

from app.api.deps import AuthenticatedKey
from app.billing.pricing import cost_for_deployment
from app.catalog import load_catalog
from app.db.models import RequestLog
from app.providers import ProviderError
from app.routing.types import Attempt, StreamHandle, start_timer
from app.services import streaming
from app.services.streaming import SSE_DONE, StreamRelayResponse, StreamStats, stream_chunks
from app.usage.estimate import estimate_input_tokens, estimate_output_tokens
from tests.conftest import TEST_CATALOG_PATH
from tests.fakes import FakeStep, FakeUpstreamStream, Hang, make_stream
from tests.helpers import CreateApiKey

ALIAS = "test-chat"
DEPLOYMENT = load_catalog(TEST_CATALOG_PATH).get(ALIAS).deployments[0]
INTERRUPTED = "stream_interrupted"
MESSAGES: list[dict[str, Any]] = [{"role": "user", "content": "Say hello to the gateway"}]


@pytest.fixture
def session_factory(db_session: AsyncSession) -> async_sessionmaker[AsyncSession]:
    """New sessions on the test connection, inside the rolled-back transaction."""
    return async_sessionmaker(
        bind=db_session.bind, join_transaction_mode="create_savepoint", expire_on_commit=False
    )


@pytest_asyncio.fixture
async def api_key(create_api_key: CreateApiKey) -> AuthenticatedKey:
    model, _ = await create_api_key()
    return AuthenticatedKey(id=model.id, name=model.name)


class Relay:
    """One stream_chunks run over a fake upstream whose first chunk is already read."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        api_key: AuthenticatedKey,
    ) -> None:
        self._session_factory = session_factory
        self._api_key = api_key
        self.request_id = uuid.uuid4()
        self.stats = StreamStats(started_at=start_timer())

    async def start(
        self, steps: Sequence[FakeStep], include_usage: bool = False
    ) -> AsyncGenerator[bytes, None]:
        """Build the handle the router would return, and the (unstarted) relay over it."""
        self.upstream = FakeUpstreamStream(steps)
        handle = StreamHandle(
            deployment=DEPLOYMENT,
            attempts=(_ok_attempt(),),
            first_chunk=await anext(self.upstream.chunks),
            first_chunk_at=start_timer(),
            upstream=self.upstream,
        )
        return stream_chunks(
            handle,
            ALIAS,
            include_usage,
            str(self.request_id),
            self.stats,
            self._session_factory,
            self._api_key,
            MESSAGES,
        )

    async def run(self, steps: Sequence[FakeStep], include_usage: bool = False) -> list[bytes]:
        """Relay the whole stream and return every event."""
        return [event async for event in await self.start(steps, include_usage)]


@pytest.fixture
def relay(session_factory: async_sessionmaker[AsyncSession], api_key: AuthenticatedKey) -> Relay:
    return Relay(session_factory, api_key)


def _ok_attempt() -> Attempt:
    return Attempt(
        attempt_no=1,
        deployment=DEPLOYMENT.name,
        provider=DEPLOYMENT.provider,
        model_id=DEPLOYMENT.model_id,
        ok=True,
        status_code=200,
        error_kind=None,
        error_message=None,
        latency_ms=1,
    )


def _payload(event: bytes) -> dict[str, Any]:
    assert event.startswith(b"data: ") and event.endswith(b"\n\n")
    data: dict[str, Any] = json.loads(event.removeprefix(b"data: "))
    return data


def _contents(events: list[bytes]) -> list[str]:
    return [_payload(event)["choices"][0]["delta"]["content"] for event in events]


async def _only_row(db_session: AsyncSession, relay: Relay) -> RequestLog:
    """The single requests row, which must describe ``relay``'s run."""
    rows = (await db_session.scalars(select(RequestLog))).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.id == relay.request_id
    assert (row.stream, row.status_code, row.final_deployment) == (True, 200, DEPLOYMENT.name)
    return row


@pytest.mark.parametrize(
    ("failure", "message", "code"),
    [
        pytest.param(
            {"error": {"code": 502, "message": "upstream broke"}},
            "upstream broke",
            "upstream_stream_error",
            id="b1-error-chunk",
        ),
        pytest.param(
            ProviderError(provider="fake", kind="timeout", message="read timeout"),
            "read timeout",
            "upstream_timeout",
            id="b2-read-timeout",
        ),
    ],
)
async def test_mid_stream_failure_sends_one_error_event_then_done(
    relay: Relay, db_session: AsyncSession, failure: FakeStep, message: str, code: str
) -> None:
    content = make_stream(["Hel", "lo"])[:2]
    never_relayed = make_stream(["late"])[0]

    events = await relay.run([*content, failure, never_relayed])

    assert events[-1] == SSE_DONE
    assert _contents(events[:-2]) == ["Hel", "lo"]
    assert _payload(events[-2]) == {
        "error": {
            "message": f"The upstream failed mid-stream: {message}",
            "type": "server_error",
            "param": None,
            "code": code,
        }
    }
    assert relay.upstream.close_count == 1
    assert (relay.stats.error_message, relay.stats.cancelled) == (message, False)
    row = await _only_row(db_session, relay)
    assert (row.error_type, row.error_message) == (INTERRUPTED, f"{code}: {message}")
    assert (row.cancelled, row.usage_estimated) == (False, True)
    assert row.input_tokens > 0 and row.output_tokens > 0
    assert row.cost > 0


@pytest.mark.parametrize(
    "consumed",
    [pytest.param(1, id="b3-first-event"), pytest.param(2, id="b3-mid-stream")],
)
async def test_closing_the_relay_records_a_cancelled_request(
    relay: Relay, db_session: AsyncSession, consumed: int
) -> None:
    agen = await relay.start(make_stream(["Hel", "lo"]))
    events = [await anext(agen) for _ in range(consumed)]
    forwarded = "".join(_contents(events))
    assert relay.upstream.close_count == 0

    await agen.aclose()

    assert [event async for event in agen] == []
    assert SSE_DONE not in events
    assert not any("error" in _payload(event) for event in events)
    assert relay.upstream.close_count == 1
    assert relay.stats.cancelled is True
    row = await _only_row(db_session, relay)
    assert (row.cancelled, row.error_type, row.usage_estimated) == (True, None, True)
    assert row.input_tokens == estimate_input_tokens(MESSAGES) > 0
    assert row.output_tokens == estimate_output_tokens(forwarded) > 0
    assert row.cost == cost_for_deployment(DEPLOYMENT, row.input_tokens, row.output_tokens) > 0


async def test_cancel_after_a_chunk_with_usage_bills_that_usage(
    relay: Relay, db_session: AsyncSession
) -> None:
    chunks = make_stream(["Hel", "lo"], usage=(31, 17))
    agen = await relay.start(chunks)
    for _ in chunks:  # up to the usage chunk, short of [DONE]
        await anext(agen)

    await agen.aclose()

    assert relay.upstream.close_count == 1
    row = await _only_row(db_session, relay)
    assert (row.cancelled, row.error_type, row.usage_estimated) == (True, None, False)
    assert (row.input_tokens, row.output_tokens) == (31, 17)
    assert row.cost == cost_for_deployment(DEPLOYMENT, 31, 17)


async def test_cancel_after_an_empty_first_chunk_bills_only_the_prompt(
    relay: Relay, db_session: AsyncSession
) -> None:
    agen = await relay.start(make_stream(["", "never read"]))
    await anext(agen)

    await agen.aclose()

    row = await _only_row(db_session, relay)
    assert (row.cancelled, row.error_type, row.usage_estimated) == (True, None, True)
    assert row.input_tokens == estimate_input_tokens(MESSAGES) > 0
    assert row.output_tokens == 0


async def test_usage_is_recorded_from_the_raw_chunk_but_not_forwarded(
    relay: Relay, db_session: AsyncSession
) -> None:
    chunks = make_stream(["Hi"], usage=(1000, 500))

    events = await relay.run(chunks, include_usage=False)

    assert events[-1] == SSE_DONE
    # The usage chunk also has choices, so it is still sent, just without its usage.
    assert len(events) == len(chunks) + 1
    assert all("usage" not in _payload(event) for event in events[:-1])
    assert relay.upstream.close_count == 1
    row = await _only_row(db_session, relay)
    assert (row.input_tokens, row.output_tokens) == (1000, 500)
    assert (row.error_type, row.cancelled) == (None, False)


async def test_first_chunk_with_choices_and_usage_is_split_when_requested(
    relay: Relay, db_session: AsyncSession
) -> None:
    both = make_stream(["Hi"], usage=(3, 4))[-1]

    events = await relay.run([both], include_usage=True)

    choices_chunk, usage_chunk = [_payload(event) for event in events[:-1]]
    assert choices_chunk["choices"] and "usage" not in choices_chunk
    assert usage_chunk["choices"] == []
    assert usage_chunk["usage"]["total_tokens"] == 7
    row = await _only_row(db_session, relay)
    assert (row.input_tokens, row.output_tokens) == (3, 4)


async def test_c5_usage_only_chunk_is_skipped_without_include_usage(
    relay: Relay, db_session: AsyncSession
) -> None:
    chunks = make_stream(["Hi"], usage=(3, 4), final_with_choices=False)

    events = await relay.run(chunks, include_usage=False)

    assert events[-1] == SSE_DONE
    assert len(events[:-1]) == len(chunks) - 1
    assert all(_payload(event)["choices"] for event in events[:-1])
    assert relay.upstream.close_count == 1
    row = await _only_row(db_session, relay)
    assert (row.input_tokens, row.output_tokens) == (3, 4)


async def test_c6_georgian_text_is_not_escaped(relay: Relay, db_session: AsyncSession) -> None:
    text = "გამარჯობა"

    events = await relay.run(make_stream([text]))

    assert text.encode() in events[0]
    assert b"\\u" not in b"".join(events)
    assert _payload(events[0])["choices"][0]["delta"]["content"] == text
    assert relay.upstream.close_count == 1
    await _only_row(db_session, relay)


async def test_usage_only_first_chunk_is_counted_but_not_sent(
    relay: Relay, db_session: AsyncSession
) -> None:
    usage_only = make_stream([], usage=(3, 4), final_with_choices=False)[-1]

    events = await relay.run([usage_only])

    assert events == [SSE_DONE]
    row = await _only_row(db_session, relay)
    assert (row.input_tokens, row.output_tokens) == (3, 4)


async def test_cancel_while_waiting_on_upstream_closes_it_and_records(
    relay: Relay, db_session: AsyncSession
) -> None:
    hang = Hang()
    agen = await relay.start([*make_stream(["Hi"])[:1], hang])
    events: list[bytes] = []

    async def _consume() -> None:
        async for event in agen:
            events.append(event)

    # A cancel scope, as Starlette uses on disconnect: every later await is cancelled too.
    async with anyio.create_task_group() as group:
        group.start_soon(_consume)
        with anyio.fail_after(1):
            await hang.waiting.wait()
        group.cancel_scope.cancel()
    await asyncio.gather(*streaming._pending_writes)

    assert _contents(events) == ["Hi"]  # no error event
    assert relay.upstream.close_count == 1
    assert relay.stats.cancelled is True
    row = await _only_row(db_session, relay)
    assert (row.cancelled, row.error_type) == (True, None)


async def test_client_gone_before_the_body_still_closes_and_records(
    relay: Relay, db_session: AsyncSession
) -> None:
    agen = await relay.start(make_stream(["Hi"]))
    response = StreamRelayResponse(agen, relay.stats, headers={})

    async def _receive() -> Message:
        return {"type": "http.disconnect"}

    async def _send(message: Message) -> None:
        raise OSError("client gone")  # fails on the response start, before any body

    with pytest.raises(ClientDisconnect):
        await response({"type": "http", "asgi": {"spec_version": "2.4"}}, _receive, _send)

    assert relay.upstream.close_count == 1
    row = await _only_row(db_session, relay)
    assert (row.cancelled, row.error_type) == (True, None)
