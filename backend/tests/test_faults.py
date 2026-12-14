"""Unit tests for Fault and FaultInjector."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.catalog.models import Deployment
from app.providers.base import ProviderError
from app.routing import Fault, FaultInjector

DEPLOYMENT = Deployment(
    name="test-chat.primary",
    provider="kodikrouter",
    model_id="vendor-a/model-1",
    input_price_per_1m="1.00",
    output_price_per_1m="2.00",
)


async def _injected_error(injector: FaultInjector) -> ProviderError:
    with pytest.raises(ProviderError) as exc_info:
        await injector.check(DEPLOYMENT, "request-1")
    error = exc_info.value
    assert error.message.startswith("injected:")
    assert error.provider == DEPLOYMENT.provider
    return error


def _injector(fault: Fault) -> FaultInjector:
    injector = FaultInjector()
    injector.set(DEPLOYMENT.name, fault)
    return injector


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"status_code": None}, id="neither"),
        pytest.param({"status_code": 503, "timeout": True}, id="both"),
        pytest.param({"status_code": 399}, id="status-399"),
        pytest.param({"status_code": 600}, id="status-600"),
        pytest.param({"status_code": 503, "delay_ms": 30_001}, id="delay-30001"),
        pytest.param({"status_code": 503, "times": 0}, id="times-0"),
        pytest.param({"status_code": 503, "after_chunks": 0}, id="after-chunks-0"),
        pytest.param({"status_code": None, "after_chunks": 1}, id="after-chunks-alone"),
    ],
)
def test_invalid_fault_is_rejected(fields: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        Fault(**fields)


async def test_check_without_a_fault_returns() -> None:
    await FaultInjector().check(DEPLOYMENT, "request-1")


@pytest.mark.parametrize(("status", "retryable"), [(503, True), (400, False)])
async def test_status_fault_raises_http_error(status: int, retryable: bool) -> None:
    error = await _injected_error(_injector(Fault(status_code=status)))

    assert (error.kind, error.status_code, error.retryable) == ("http", status, retryable)


async def test_timeout_fault_raises_retryable_timeout() -> None:
    error = await _injected_error(_injector(Fault(status_code=None, timeout=True)))

    assert (error.kind, error.status_code, error.retryable) == ("timeout", None, True)


async def test_limited_fault_is_removed_after_its_last_use() -> None:
    injector = _injector(Fault(status_code=503, times=2))

    await _injected_error(injector)
    assert injector.list()[DEPLOYMENT.name].times == 1
    await _injected_error(injector)
    await injector.check(DEPLOYMENT, "request-3")

    assert injector.list() == {}


async def test_delay_is_slept_in_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)

    await _injected_error(_injector(Fault(status_code=503, delay_ms=250)))

    sleep.assert_awaited_once_with(0.25)


async def test_non_streaming_check_ignores_a_mid_stream_fault() -> None:
    fault = Fault(status_code=503, after_chunks=2, times=1, delay_ms=250)
    injector = _injector(fault)

    assert await injector.check(DEPLOYMENT, "request-1") is None

    assert injector.list() == {DEPLOYMENT.name: fault}


async def test_streaming_check_claims_a_mid_stream_fault_without_raising() -> None:
    fault = Fault(status_code=503, after_chunks=2, times=1)
    injector = _injector(fault)

    assert await injector.check(DEPLOYMENT, "request-1", streaming=True) == fault

    assert injector.list() == {}


async def test_streaming_check_still_raises_a_fault_without_after_chunks() -> None:
    injector = _injector(Fault(status_code=503))

    with pytest.raises(ProviderError):
        await injector.check(DEPLOYMENT, "request-1", streaming=True)
