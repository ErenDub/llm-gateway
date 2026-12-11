"""Tests for ProviderRegistry."""

import logging
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest

from app.providers.registry import ProviderRegistry


class FakeProvider:
    """Minimal Provider that records aclose() calls and can be told to fail."""

    def __init__(self, name: str, fail_on_close: bool = False) -> None:
        self.name = name
        self.fail_on_close = fail_on_close
        self.closed = False

    async def chat(self, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def stream(
        self, model_id: str, payload: dict[str, Any]
    ) -> AbstractAsyncContextManager[AsyncIterator[dict[str, Any]]]:
        raise NotImplementedError

    async def aclose(self) -> None:
        self.closed = True
        if self.fail_on_close:
            raise RuntimeError(f"{self.name} failed to close")


async def test_aclose_all_continues_after_a_failing_provider(
    caplog: pytest.LogCaptureFixture,
) -> None:
    providers = [
        FakeProvider("first"),
        FakeProvider("broken", fail_on_close=True),
        FakeProvider("last"),
    ]
    registry = ProviderRegistry(providers)

    with caplog.at_level(logging.ERROR, logger="app.providers.registry"):
        await registry.aclose_all()

    assert all(p.closed for p in providers)
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "'broken'" in errors[0].getMessage()
    assert errors[0].exc_info is not None
