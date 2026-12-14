"""Unit tests for Router.open_stream fallback (FakeProvider; no HTTP, no app).

Test ids A1-A12 are the rows of the streaming routing matrix.
"""

import asyncio
from typing import Any

import pytest

from app.api.errors import GatewayError
from app.catalog import Catalog, load_catalog
from app.providers import ProviderError
from app.providers.registry import KODIKROUTER, ProviderRegistry
from app.routing import Fault, FaultInjector, Router, RoutingFailed
from app.routing.types import StreamHandle
from tests.conftest import TEST_CATALOG_PATH
from tests.fakes import FakeProvider, FakeStreamOutcome, Hang, make_stream
from tests.test_router import (
    CHAT_DEPLOYMENTS,
    REQUEST_ID,
    Expected,
    assert_attempts,
    connection_error,
    http_error,
    timeout_error,
)

PAYLOAD: dict[str, Any] = {
    "model": "test-chat",
    "messages": [{"role": "user", "content": "hi"}],
    "stream": True,
    # The router must override this: usage is always requested from upstream.
    "stream_options": {"include_usage": False},
}
CHUNKS = make_stream(["Hel", "lo"], usage=(3, 4))
OK = Expected(status_code=200)


def error_event(code: int) -> list[dict[str, Any]]:
    """A stream whose first event is an upstream error."""
    return [{"error": {"code": code, "message": f"upstream said {code}"}}]


def malformed_chunk_error() -> ProviderError:
    """What the real provider raises for an unparseable SSE chunk."""
    error = ProviderError(
        KODIKROUTER, "http", "Malformed stream chunk from upstream", status_code=502
    )
    error.retryable = False
    return error


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(TEST_CATALOG_PATH)


def make_router(catalog: Catalog, outcomes: list[FakeStreamOutcome]) -> tuple[Router, FakeProvider]:
    """Script one outcome per deployment in order; unscripted deployments fail if called."""
    script = {
        model_id: [outcome]
        for (_, model_id), outcome in zip(CHAT_DEPLOYMENTS, outcomes, strict=False)
    }
    provider = FakeProvider(script, name=KODIKROUTER)
    return Router(catalog, ProviderRegistry([provider])), provider


def assert_calls(provider: FakeProvider, called: int) -> None:
    """The first ``called`` deployments were each called once, in order, asking for usage."""
    model_ids = [model_id for _, model_id in CHAT_DEPLOYMENTS]
    assert [model_id for model_id, _ in provider.calls] == model_ids[:called]
    for model_id in model_ids[called:]:
        assert provider.calls_for(model_id) == 0
    for _, payload in provider.calls:
        assert payload["stream"] is True
        assert payload["stream_options"] == {"include_usage": True}
        assert payload["messages"] == PAYLOAD["messages"]


async def assert_served_after(
    catalog: Catalog, failures: list[tuple[FakeStreamOutcome, Expected]]
) -> None:
    """Each failure falls back to the next deployment, and the one after them serves."""
    router, provider = make_router(catalog, [*(outcome for outcome, _ in failures), CHUNKS])

    handle = await router.open_stream("test-chat", PAYLOAD, REQUEST_ID)

    served = len(failures) + 1
    assert handle.deployment.name == CHAT_DEPLOYMENTS[served - 1][0]
    assert handle.first_chunk == CHUNKS[0]
    assert handle.first_chunk["choices"][0]["delta"]["content"] == "Hel"
    assert_attempts(handle.attempts, [*(want for _, want in failures), OK], CHAT_DEPLOYMENTS)
    assert_calls(provider, served)
    # Failures raised on open create no stream; every other failed stream is closed once.
    *failed_streams, serving = provider.streams
    assert len(failed_streams) == sum(not isinstance(o, ProviderError) for o, _ in failures)
    assert [stream.close_count for stream in failed_streams] == [1] * len(failed_streams)
    assert handle.upstream is serving
    assert (serving.closed, serving.close_count) == (False, 0)
    assert [chunk async for chunk in handle.upstream.chunks] == CHUNKS[1:]


async def assert_routing_fails(
    catalog: Catalog, outcomes: list[FakeStreamOutcome], expected: list[Expected]
) -> ProviderError:
    """Routing fails after ``expected`` attempts; return the error it failed with."""
    router, provider = make_router(catalog, outcomes)

    with pytest.raises(RoutingFailed) as exc_info:
        await router.open_stream("test-chat", PAYLOAD, REQUEST_ID)

    failed = exc_info.value
    assert_attempts(failed.attempts, expected, CHAT_DEPLOYMENTS)
    assert_calls(provider, len(expected))
    opened = sum(not isinstance(o, ProviderError) for o in outcomes[: len(expected)])
    assert [stream.close_count for stream in provider.streams] == [1] * opened
    assert (failed.error.status_code, failed.error.kind) == (
        expected[-1].status_code,
        expected[-1].error_kind,
    )
    return failed.error


async def test_a1_first_deployment_serves(catalog: Catalog) -> None:
    await assert_served_after(catalog, [])


@pytest.mark.parametrize("status", [429, 502, 503, 504])
async def test_a2_retryable_status_on_open_falls_back(catalog: Catalog, status: int) -> None:
    await assert_served_after(catalog, [(http_error(status), Expected(status, "http"))])


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(timeout_error(), id="timeout"),
        pytest.param(connection_error(), id="connection"),
    ],
)
async def test_a3_transport_error_on_open_falls_back(
    catalog: Catalog, error: ProviderError
) -> None:
    await assert_served_after(catalog, [(error, Expected(None, error.kind))])


async def test_a4_timeout_reading_first_chunk_falls_back(catalog: Catalog) -> None:
    await assert_served_after(catalog, [([timeout_error()], Expected(None, "timeout"))])


async def test_a5_retryable_error_event_falls_back(catalog: Catalog) -> None:
    await assert_served_after(catalog, [(error_event(503), Expected(503, "http"))])


async def test_a6_non_retryable_error_event_stops(catalog: Catalog) -> None:
    error = await assert_routing_fails(catalog, [error_event(400)], [Expected(400, "http")])

    assert error.retryable is False
    assert error.message == "upstream said 400"


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 500])
async def test_a7_non_retryable_status_on_open_stops(catalog: Catalog, status: int) -> None:
    scripted = http_error(status)

    error = await assert_routing_fails(catalog, [scripted], [Expected(status, "http")])

    assert error is scripted
    assert error.retryable is False


async def test_a8_empty_stream_is_a_non_retryable_bad_gateway(catalog: Catalog) -> None:
    error = await assert_routing_fails(catalog, [[]], [Expected(502, "http")])

    assert error.retryable is False
    assert error.message == "Empty stream from upstream"


async def test_a9_invalid_first_chunk_is_not_retried(catalog: Catalog) -> None:
    scripted = malformed_chunk_error()

    error = await assert_routing_fails(catalog, [[scripted]], [Expected(502, "http")])

    assert error is scripted
    assert error.retryable is False


@pytest.mark.parametrize(
    "outcomes",
    [
        pytest.param([http_error(503), http_error(400)], id="on-open"),
        pytest.param([error_event(503), error_event(400)], id="first-event"),
    ],
)
async def test_a10_retryable_then_non_retryable_stops_at_attempt_two(
    catalog: Catalog, outcomes: list[FakeStreamOutcome]
) -> None:
    expected = [Expected(503, "http"), Expected(400, "http")]

    error = await assert_routing_fails(catalog, outcomes, expected)

    assert error.retryable is False


@pytest.mark.parametrize(
    "outcomes",
    [
        pytest.param([http_error(503), http_error(502), http_error(504)], id="on-open"),
        pytest.param([error_event(503), error_event(502), error_event(504)], id="first-event"),
    ],
)
async def test_a11_all_deployments_fail_with_last_error(
    catalog: Catalog, outcomes: list[FakeStreamOutcome]
) -> None:
    expected = [Expected(503, "http"), Expected(502, "http"), Expected(504, "http")]

    error = await assert_routing_fails(catalog, outcomes, expected)

    assert error.retryable is True


async def test_cancel_while_reading_first_chunk_closes_upstream(catalog: Catalog) -> None:
    hang = Hang()
    router, provider = make_router(catalog, [[hang]])
    task = asyncio.create_task(router.open_stream("test-chat", PAYLOAD, REQUEST_ID))
    await asyncio.wait_for(hang.waiting.wait(), timeout=1)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert [stream.close_count for stream in provider.streams] == [1]
    assert_calls(provider, 1)


async def test_a12_unknown_alias_is_model_not_found_without_calls(catalog: Catalog) -> None:
    router, provider = make_router(catalog, [])

    with pytest.raises(GatewayError) as exc_info:
        await router.open_stream("no-such-model", PAYLOAD, REQUEST_ID)

    assert (exc_info.value.status_code, exc_info.value.code) == (404, "model_not_found")
    assert provider.calls == []
    assert provider.streams == []


# --- Mid-stream fault injection (after_chunks) ------------------------------------

PRIMARY_DEPLOYMENT = CHAT_DEPLOYMENTS[0][0]


async def open_faulted(
    catalog: Catalog, fault: Fault, steps: list[dict[str, Any]]
) -> tuple[StreamHandle, FakeProvider]:
    """Open a stream on the primary with ``fault`` active on it."""
    router, provider = make_router(catalog, [steps])
    router.faults = FaultInjector()
    router.faults.set(PRIMARY_DEPLOYMENT, fault)
    handle = await router.open_stream("test-chat", PAYLOAD, REQUEST_ID)
    return handle, provider


async def read_all(handle: StreamHandle) -> list[dict[str, Any]]:
    return [handle.first_chunk] + [chunk async for chunk in handle.upstream.chunks]


@pytest.mark.parametrize("after", [1, 2, len(CHUNKS)])
async def test_status_fault_replaces_the_stream_after_n_chunks(
    catalog: Catalog, after: int
) -> None:
    handle, provider = await open_faulted(
        catalog, Fault(status_code=429, after_chunks=after), CHUNKS
    )

    chunks = await read_all(handle)

    message = f"injected: mid-stream failure after {after} chunks"
    assert chunks == [*CHUNKS[:after], {"error": {"code": 429, "message": message}}]
    # Output has started, so the retryable code causes no fallback.
    assert_attempts(handle.attempts, [OK], CHAT_DEPLOYMENTS)
    assert_calls(provider, 1)


async def test_timeout_fault_raises_a_read_timeout_after_n_chunks(catalog: Catalog) -> None:
    fault = Fault(status_code=None, timeout=True, after_chunks=2)
    handle, _ = await open_faulted(catalog, fault, CHUNKS)
    received: list[dict[str, Any]] = []

    with pytest.raises(ProviderError) as exc_info:
        async for chunk in handle.upstream.chunks:
            received.append(chunk)

    assert received == CHUNKS[1:2]
    error = exc_info.value
    assert (error.provider, error.kind, error.status_code) == (KODIKROUTER, "timeout", None)
    assert error.message == "injected: timeout after 2 chunks"


async def test_fault_beyond_the_end_of_the_stream_never_fires(catalog: Catalog) -> None:
    fault = Fault(status_code=503, after_chunks=len(CHUNKS) + 1)
    handle, _ = await open_faulted(catalog, fault, CHUNKS)

    assert await read_all(handle) == CHUNKS
    assert handle.upstream.done_seen


async def test_closing_a_faulted_stream_closes_the_upstream(catalog: Catalog) -> None:
    handle, provider = await open_faulted(catalog, Fault(status_code=503, after_chunks=2), CHUNKS)

    await handle.upstream.aclose()

    assert provider.streams[0].closed
