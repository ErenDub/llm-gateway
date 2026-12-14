"""In-memory test doubles for the gateway's upstream provider interface."""

import asyncio
import copy
import json
from collections import deque
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, TypeAlias

import pytest

from app.providers import ProviderError, UpstreamStream
from tests.upstream import SAMPLES_PATH

FakeOutcome: TypeAlias = dict[str, Any] | ProviderError


class Hang:
    """A stream step where the upstream goes silent until the reader is cancelled."""

    def __init__(self) -> None:
        self.waiting = asyncio.Event()  # set once the reader is blocked here


# A chunk to yield, an error to raise, or a point where the stream hangs.
FakeStep: TypeAlias = dict[str, Any] | ProviderError | Hang
# The steps of an opened stream, or an error raised on open.
FakeStreamOutcome: TypeAlias = Sequence[FakeStep] | ProviderError


class FakeUpstreamStream:
    """Scripted UpstreamStream that records how it was closed.

    ``close_count`` counts every ``aclose()`` call, so a double close is visible.
    """

    def __init__(self, steps: Sequence[FakeStep]) -> None:
        self.done_seen = False  # set once every step has been replayed
        self.closed = False
        self.close_count = 0
        self._chunks = self._replay(copy.copy(steps))

    @property
    def chunks(self) -> AsyncIterator[dict[str, Any]]:
        """The scripted chunks; a ProviderError step is raised when reached."""
        return self._chunks

    async def aclose(self) -> None:
        """Mark the stream closed and stop the chunk iterator."""
        self.close_count += 1
        self.closed = True
        await self._chunks.aclose()

    async def _replay(self, steps: Sequence[FakeStep]) -> AsyncGenerator[dict[str, Any]]:
        for step in steps:
            if isinstance(step, ProviderError):
                raise step
            elif isinstance(step, Hang):
                step.waiting.set()
                await asyncio.Event().wait()  # never set: only cancellation gets past
            else:
                yield copy.deepcopy(step)
        self.done_seen = True


class FakeProvider:
    """Scripted Provider: each call consumes the next outcome for its model_id.

    For ``chat()`` an outcome is a chat-completion body (returned) or a ProviderError
    (raised). For ``open_stream()`` it is a list of steps (chunk dicts and ProviderErrors
    raised while reading, e.g. ``kind="timeout"``) or a ProviderError raised on open.
    Every call is recorded in ``calls`` as ``(model_id, payload)`` before it is resolved,
    and every opened stream is kept in ``streams``. Calling a model with no outcomes left,
    or with an outcome meant for the other method, fails the test via ``pytest.fail``,
    which raises a BaseException so application code catching ``Exception`` cannot swallow it.
    """

    def __init__(
        self,
        script: Mapping[str, Sequence[FakeOutcome | FakeStreamOutcome]],
        name: str = "fake",
    ) -> None:
        self.name = name
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.streams: list[FakeUpstreamStream] = []
        self._script: dict[str, deque[FakeOutcome | FakeStreamOutcome]] = {
            model_id: deque(outcomes) for model_id, outcomes in script.items()
        }

    async def chat(self, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Record the call, then return or raise the next scripted outcome."""
        outcome = self._record_call(model_id, payload)
        if isinstance(outcome, ProviderError):
            raise outcome
        if not isinstance(outcome, dict):
            pytest.fail(f"FakeProvider: chat() got stream steps for model {model_id!r}")
        return copy.deepcopy(outcome)

    async def open_stream(self, model_id: str, payload: dict[str, Any]) -> UpstreamStream:
        """Record the call, then open the next scripted stream or raise its open error."""
        outcome = self._record_call(model_id, payload)
        if isinstance(outcome, ProviderError):
            raise outcome
        if isinstance(outcome, dict):
            pytest.fail(f"FakeProvider: open_stream() got a chat body for model {model_id!r}")
        stream = FakeUpstreamStream(outcome)
        self.streams.append(stream)
        return stream

    def stream(
        self, model_id: str, payload: dict[str, Any]
    ) -> AbstractAsyncContextManager[AsyncIterator[dict[str, Any]]]:
        """Not scripted: the gateway streams through ``open_stream``."""
        raise NotImplementedError("FakeProvider.stream is not implemented")

    async def aclose(self) -> None:
        """Nothing to release."""

    def calls_for(self, model_id: str) -> int:
        """Number of chat() and open_stream() calls made for ``model_id``."""
        return sum(1 for called, _ in self.calls if called == model_id)

    def _record_call(
        self, model_id: str, payload: dict[str, Any]
    ) -> FakeOutcome | FakeStreamOutcome:
        self.calls.append((model_id, copy.deepcopy(payload)))
        remaining = self._script.get(model_id)
        if not remaining:
            pytest.fail(f"FakeProvider: unexpected call for model {model_id!r} (no outcomes left)")
        return remaining.popleft()


def make_stream(
    texts: Sequence[str],
    usage: tuple[int, int] | None = None,
    final_with_choices: bool = True,
) -> list[dict[str, Any]]:
    """Build a KodikRouter-shaped chunk list from the recorded samples.

    One delta chunk per text (the first also carries the role) and a finish chunk. With
    ``usage`` as ``(input, output)`` tokens, a final chunk carrying usage follows; like
    KodikRouter it repeats the finish choice unless ``final_with_choices`` is False.
    """
    samples: dict[str, dict[str, Any]] = json.loads(SAMPLES_PATH.read_text())
    chunks = [_delta_chunk(samples["stream_chunk"], text, i == 0) for i, text in enumerate(texts)]
    chunks.append(samples["finish_chunk"])
    if usage is not None:
        chunks.append(_usage_chunk(samples["final_chunk_with_usage"], usage, final_with_choices))
    return chunks


def _delta_chunk(sample: dict[str, Any], text: str, is_first: bool) -> dict[str, Any]:
    chunk = copy.deepcopy(sample)
    delta = {"role": "assistant", "content": text} if is_first else {"content": text}
    chunk["choices"][0]["delta"] = delta
    return chunk


def _usage_chunk(
    sample: dict[str, Any], usage: tuple[int, int], with_choices: bool
) -> dict[str, Any]:
    chunk = copy.deepcopy(sample)
    input_tokens, output_tokens = usage
    chunk["usage"].update(
        prompt_tokens=input_tokens,
        completion_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
    )
    if not with_choices:
        no_choices: list[dict[str, Any]] = []
        chunk["choices"] = no_choices
    return chunk
