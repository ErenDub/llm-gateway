"""respx helpers that script the upstream chat-completions endpoint per model."""

import json
from collections import deque
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, TypeAlias

import httpx
import pytest
import respx

UPSTREAM_CHAT_URL = "https://upstream.test/v1/chat/completions"
SAMPLES_PATH = Path(__file__).parent / "fixtures" / "kodikrouter_samples.json"

# An httpx.Response to return, or a request error (instance or class) to raise.
Outcome: TypeAlias = httpx.Response | httpx.RequestError | type[httpx.RequestError]


def ok_response(
    content: str | None = "hi", prompt_tokens: int = 10, completion_tokens: int = 5
) -> httpx.Response:
    """A successful OpenAI chat completion with usage."""
    body: dict[str, Any] = {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "created": 1_700_000_000,
        "model": "upstream-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
    }
    return httpx.Response(200, json=body)


def sample_stream_chunks() -> list[dict[str, Any]]:
    """Three real KodikRouter chunks: content, finish, and finish with usage."""
    samples: dict[str, dict[str, Any]] = json.loads(SAMPLES_PATH.read_text())
    return [
        samples["stream_chunk"],
        samples["finish_chunk"],
        samples["final_chunk_with_usage"],
    ]


def sse_response(chunks: Sequence[dict[str, Any]], done: bool = True) -> httpx.Response:
    """A 200 text/event-stream response: one ``data:`` event per chunk, then ``[DONE]``.

    With ``done=False`` the body just ends after the last chunk.
    """
    events = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    if done:
        events.append("data: [DONE]\n\n")
    body = "".join(events).encode()
    return httpx.Response(200, content=body, headers={"Content-Type": "text/event-stream"})


class UpstreamMock:
    """Serves scripted outcomes per upstream model and records sent payloads.

    A single outcome is served for every call to that model; a sequence is consumed in
    order. An unscripted model or an exhausted sequence fails the test via ``pytest.fail``.
    """

    def __init__(self, outcomes: Mapping[str, Outcome | Sequence[Outcome]]) -> None:
        self.payloads: list[dict[str, Any]] = []
        self._repeat: dict[str, Outcome] = {}
        self._queued: dict[str, deque[Outcome]] = {}
        for model_id, outcome in outcomes.items():
            if isinstance(outcome, Sequence):
                self._queued[model_id] = deque(outcome)
            else:
                self._repeat[model_id] = outcome

    def calls_for(self, model_id: str) -> int:
        """Number of upstream requests sent for ``model_id``."""
        return len(self.payloads_for(model_id))

    def payloads_for(self, model_id: str) -> list[dict[str, Any]]:
        """JSON payloads sent upstream for ``model_id``, in order."""
        return [payload for payload in self.payloads if payload.get("model") == model_id]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """respx side_effect: record the payload, then return or raise its outcome."""
        payload: dict[str, Any] = json.loads(request.content)
        self.payloads.append(payload)
        return _resolve(self._next_outcome(str(payload.get("model"))), request)

    def _next_outcome(self, model_id: str) -> Outcome:
        if model_id in self._repeat:
            return self._repeat[model_id]
        queued = self._queued.get(model_id)
        if not queued:
            pytest.fail(f"Upstream mock: unexpected call for model {model_id!r}")
        return queued.popleft()


def _resolve(outcome: Outcome, request: httpx.Request) -> httpx.Response:
    """Return a fresh copy of a scripted response, or raise a scripted error."""
    if isinstance(outcome, httpx.Response):
        return httpx.Response(outcome.status_code, headers=outcome.headers, content=outcome.content)
    if isinstance(outcome, type):
        raise outcome(f"scripted {outcome.__name__}", request=request)
    raise outcome


def mock_chat_upstream(
    respx_mock: respx.MockRouter, outcomes: Mapping[str, Outcome | Sequence[Outcome]]
) -> UpstreamMock:
    """Route POST /v1/chat/completions on the test upstream to per-model outcomes."""
    upstream = UpstreamMock(outcomes)
    respx_mock.post(UPSTREAM_CHAT_URL).mock(side_effect=upstream)
    return upstream
