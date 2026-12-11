"""Self-tests for the FakeProvider test double."""

import pytest

from app.providers import Provider, ProviderError
from tests.fakes import FakeProvider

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
