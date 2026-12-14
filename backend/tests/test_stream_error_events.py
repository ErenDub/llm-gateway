"""The error event stream_chunks emits when a stream fails after its first chunk."""

import asyncio
from typing import Any

import pytest

from app.providers import ProviderError
from app.services.streaming import SSE_DONE
from tests.fakes import FakeStep, FakeUpstreamStream, Hang, make_stream
from tests.test_stream_chunks import (
    ALIAS,
    DEPLOYMENT,
    Relay,
    _payload,
    api_key,
    relay,
    session_factory,
)

__all__ = ["api_key", "relay", "session_factory"]  # fixtures used by the tests below

PREFIX = "The upstream failed mid-stream: "
CONTENT = make_stream(["Hel", "lo"])[:2]


def _event(message: str, type: str, code: str | None) -> dict[str, Any]:
    return {"error": {"message": PREFIX + message, "type": type, "param": None, "code": code}}


async def _error_event(relay: Relay, failure: FakeStep) -> dict[str, Any]:
    """Relay two chunks and then ``failure``; return the error event sent before [DONE]."""
    events = await relay.run([*CONTENT, failure, make_stream(["late"])[0]])
    assert events[-1] == SSE_DONE
    assert len(events) == len(CONTENT) + 2  # one error event, nothing after the failure
    return _payload(events[-2])


@pytest.mark.parametrize(
    ("detail", "type"),
    [
        ({"code": 429, "message": "boom"}, "rate_limit_error"),
        ({"code": 400, "message": "boom"}, "invalid_request_error"),
        ({"code": 401, "message": "boom"}, "server_error"),
        ({"code": 503, "message": "boom"}, "server_error"),
        ({"code": "429", "message": "boom"}, "server_error"),
        ({"message": "boom"}, "server_error"),
    ],
)
async def test_error_chunk_becomes_a_stream_error_typed_by_status(
    relay: Relay, detail: dict[str, Any], type: str
) -> None:
    event = await _error_event(relay, {"error": detail})

    assert event == _event("boom", type, "upstream_stream_error")


async def test_error_chunk_without_a_message_gets_a_default_one(relay: Relay) -> None:
    event = await _error_event(relay, {"error": "broken"})

    assert event == _event("Upstream stream error", "server_error", "upstream_stream_error")


@pytest.mark.parametrize(
    "failure",
    [
        {"error": {"code": 502, "message": f"{DEPLOYMENT.model_id} is overloaded"}},
        ProviderError("fake", "http", f"{DEPLOYMENT.model_id} is overloaded", status_code=502),
    ],
)
async def test_upstream_model_id_is_replaced_by_the_alias(relay: Relay, failure: FakeStep) -> None:
    event = await _error_event(relay, failure)

    assert event["error"]["message"] == f"{PREFIX}{ALIAS} is overloaded"


@pytest.mark.parametrize(
    ("kind", "status", "type", "code"),
    [
        ("timeout", None, "server_error", "upstream_timeout"),
        ("connection", None, "server_error", "upstream_connection_error"),
        ("http", 502, "server_error", "upstream_error"),
    ],
)
async def test_provider_error_is_mapped_like_a_failed_request(
    relay: Relay, kind: Any, status: int | None, type: str, code: str
) -> None:
    event = await _error_event(relay, ProviderError("fake", kind, "went wrong", status))

    assert event == _event("went wrong", type, code)


async def test_truncated_stream_reports_truncation(
    relay: Relay, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The fake reports [DONE] once it runs out of steps; a truncated upstream does not.
    never_done = property(lambda _: False, lambda _self, _value: None)
    monkeypatch.setattr(FakeUpstreamStream, "done_seen", never_done, raising=False)

    events = await relay.run(CONTENT)

    assert events[-1] == SSE_DONE
    assert _payload(events[-2]) == _event(
        "upstream stream ended without [DONE]", "server_error", "upstream_stream_truncated"
    )


async def test_cancelled_stream_sends_no_error_event(relay: Relay) -> None:
    hang = Hang()
    events: list[bytes] = []

    async def _consume() -> None:
        async for event in await relay.start([*CONTENT, hang]):
            events.append(event)

    task = asyncio.create_task(_consume())
    await hang.waiting.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert len(events) == len(CONTENT)
    assert not any("error" in _payload(event) for event in events)
