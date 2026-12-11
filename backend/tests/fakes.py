"""In-memory test doubles for the gateway's upstream provider interface."""

import copy
from collections import deque
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, TypeAlias

import pytest

from app.providers import ProviderError, UpstreamStream

FakeOutcome: TypeAlias = dict[str, Any] | ProviderError


class FakeProvider:
    """Scripted Provider: each chat() call consumes the next outcome for its model_id.

    An outcome is either a chat-completion body (returned) or a ProviderError (raised).
    Every call is recorded in ``calls`` as ``(model_id, payload)`` before it is resolved.
    Calling a model with no outcomes left fails the test via ``pytest.fail``, which raises
    a BaseException so application code catching ``Exception`` cannot swallow it.
    """

    def __init__(self, script: Mapping[str, Sequence[FakeOutcome]], name: str = "fake") -> None:
        self.name = name
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self._script: dict[str, deque[FakeOutcome]] = {
            model_id: deque(outcomes) for model_id, outcomes in script.items()
        }

    async def chat(self, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Record the call, then return or raise the next scripted outcome."""
        self.calls.append((model_id, copy.deepcopy(payload)))
        outcome = self._next_outcome(model_id)
        if isinstance(outcome, ProviderError):
            raise outcome
        return copy.deepcopy(outcome)

    async def open_stream(self, model_id: str, payload: dict[str, Any]) -> UpstreamStream:
        """Streaming is not scripted yet."""
        raise NotImplementedError("FakeProvider.open_stream is not implemented")

    def stream(
        self, model_id: str, payload: dict[str, Any]
    ) -> AbstractAsyncContextManager[AsyncIterator[dict[str, Any]]]:
        """Streaming is not scripted yet."""
        raise NotImplementedError("FakeProvider.stream is not implemented")

    async def aclose(self) -> None:
        """Nothing to release."""

    def calls_for(self, model_id: str) -> int:
        """Number of chat() calls made for ``model_id``."""
        return sum(1 for called, _ in self.calls if called == model_id)

    def _next_outcome(self, model_id: str) -> FakeOutcome:
        remaining = self._script.get(model_id)
        if not remaining:
            pytest.fail(f"FakeProvider: unexpected call for model {model_id!r} (no outcomes left)")
        return remaining.popleft()
