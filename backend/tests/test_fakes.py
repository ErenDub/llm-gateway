"""Self-tests for the FakeProvider test double."""

import pytest

from app.providers import Provider, ProviderError
from tests.fakes import FakeProvider, make_stream

PAYLOAD = {"messages": [{"role": "user", "content": "hi"}]}


async def test_fake_provider_serves_outcomes_in_order_and_records_calls() -> None:
    error = ProviderError(provider="fake", kind="http", message="busy", status_code=503)
    provider: Provider = FakeProvider({"m1": [error, {"id": "ok"}]})

    with pytest.raises(ProviderError) as exc_info:
        await provider.chat("m1", PAYLOAD)
    assert exc_info.value is error
    assert await provider.chat("m1", PAYLOAD) == {"id": "ok"}

    assert isinstance(provider, FakeProvider)
    assert provider.calls == [("m1", PAYLOAD), ("m1", PAYLOAD)]
    assert provider.calls_for("m1") == 2


async def test_fake_provider_fails_loudly_when_script_is_exhausted() -> None:
    provider = FakeProvider({"m1": []})

    with pytest.raises(pytest.fail.Exception, match="'m2'"):
        await provider.chat("m2", PAYLOAD)
    with pytest.raises(pytest.fail.Exception, match="'m1'"):
        await provider.chat("m1", PAYLOAD)
    assert provider.calls_for("m2") == 1


def test_fake_provider_stream_is_not_implemented() -> None:
    with pytest.raises(NotImplementedError):
        FakeProvider({}).stream("m1", PAYLOAD)


async def test_open_stream_yields_chunk_steps_and_records_calls() -> None:
    chunks = make_stream(["Hel", "lo"])
    provider = FakeProvider({"m1": [chunks]})

    upstream = await provider.open_stream("m1", PAYLOAD)

    assert [chunk async for chunk in upstream.chunks] == chunks
    assert provider.calls == [("m1", PAYLOAD)]
    assert provider.calls_for("m1") == 1


async def test_open_stream_raises_scripted_open_error_then_serves_next_outcome() -> None:
    error = ProviderError(provider="fake", kind="http", message="busy", status_code=503)
    provider = FakeProvider({"m1": [error, make_stream(["ok"])]})

    with pytest.raises(ProviderError) as exc_info:
        await provider.open_stream("m1", PAYLOAD)
    assert exc_info.value is error
    assert provider.streams == []

    upstream = await provider.open_stream("m1", PAYLOAD)
    assert provider.streams == [upstream]


async def test_stream_raises_error_step_after_earlier_chunks() -> None:
    first, *_ = make_stream(["a"])
    timeout = ProviderError(provider="fake", kind="timeout", message="read timeout")
    provider = FakeProvider({"m1": [[first, timeout]]})
    upstream = await provider.open_stream("m1", PAYLOAD)

    assert await anext(upstream.chunks) == first
    with pytest.raises(ProviderError) as exc_info:
        await anext(upstream.chunks)
    assert exc_info.value is timeout


async def test_stream_tracks_closing_and_stops_yielding() -> None:
    provider = FakeProvider({"m1": [make_stream(["a", "b"])]})
    upstream = await provider.open_stream("m1", PAYLOAD)
    await anext(upstream.chunks)
    stream = provider.streams[0]
    assert (stream.closed, stream.close_count) == (False, 0)

    await upstream.aclose()
    assert (stream.closed, stream.close_count) == (True, 1)
    assert [chunk async for chunk in upstream.chunks] == []

    await upstream.aclose()
    assert stream.close_count == 2


async def test_outcome_of_the_wrong_kind_fails_loudly() -> None:
    provider = FakeProvider({"m1": [{"id": "ok"}], "m2": [make_stream(["a"])]})

    with pytest.raises(pytest.fail.Exception, match="'m1'"):
        await provider.open_stream("m1", PAYLOAD)
    with pytest.raises(pytest.fail.Exception, match="'m2'"):
        await provider.chat("m2", PAYLOAD)


def test_make_stream_builds_deltas_finish_and_usage_chunks() -> None:
    chunks = make_stream(["Hel", "lo"], usage=(3, 4))

    assert [chunk["choices"][0]["delta"] for chunk in chunks] == [
        {"role": "assistant", "content": "Hel"},
        {"content": "lo"},
        {"role": "assistant", "content": ""},
        {"role": "assistant", "content": ""},
    ]
    assert [chunk["choices"][0]["finish_reason"] for chunk in chunks] == [
        None,
        None,
        "stop",
        "stop",
    ]
    assert ["usage" in chunk for chunk in chunks] == [False, False, False, True]
    usage = chunks[-1]["usage"]
    assert (usage["prompt_tokens"], usage["completion_tokens"], usage["total_tokens"]) == (3, 4, 7)


def test_make_stream_without_usage_ends_at_the_finish_chunk() -> None:
    chunks = make_stream(["a"])

    assert len(chunks) == 2
    assert chunks[-1]["choices"][0]["finish_reason"] == "stop"
    assert all("usage" not in chunk for chunk in chunks)


def test_make_stream_can_send_usage_without_choices() -> None:
    final = make_stream(["a"], usage=(1, 2), final_with_choices=False)[-1]

    assert final["choices"] == []
    assert final["usage"]["total_tokens"] == 3
