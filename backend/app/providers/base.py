"""Provider interface and error model for upstream LLM providers.

Retry rules (applied by the gateway's fallback logic, never by the provider itself):

- Retryable: timeouts, connection errors, and HTTP 429, 502, 503, 504.
- Not retryable: HTTP 400, 401, 402, 403, 404 and any other status.
- HTTP 500 is intentionally NOT retried: it is not in the brief's list of retryable statuses.
- Retries/fallbacks may happen only before any output has reached the client.
"""

from collections.abc import AsyncIterator, Awaitable
from contextlib import AbstractAsyncContextManager
from typing import Any, Literal, Protocol

ErrorKind = Literal["timeout", "connection", "http"]

RETRYABLE_STATUS: frozenset[int] = frozenset({429, 502, 503, 504})


def is_retryable(status_code: int | None, kind: ErrorKind) -> bool:
    """Return True if a failed upstream call may be retried on the next deployment."""
    if kind in ("timeout", "connection"):
        return True
    return status_code in RETRYABLE_STATUS


class ProviderError(Exception):
    """An upstream provider call failed."""

    def __init__(
        self,
        provider: str,
        kind: ErrorKind,
        message: str,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.kind: ErrorKind = kind
        self.message = message
        self.retryable = is_retryable(status_code, kind)

    def __str__(self) -> str:
        status = f" {self.status_code}" if self.status_code is not None else ""
        retry = "retryable" if self.retryable else "non-retryable"
        return f"{self.provider} {self.kind}{status} ({retry}): {self.message}"


class UpstreamStream(Protocol):
    """An opened upstream streaming response: parsed SSE chunks plus explicit cleanup."""

    @property
    def chunks(self) -> AsyncIterator[dict[str, Any]]:
        """Parsed SSE chunks; iteration errors are raised as ProviderError."""
        ...

    @property
    def done_seen(self) -> bool:
        """Whether ``[DONE]`` arrived; meaningful once ``chunks`` is exhausted."""
        ...

    async def aclose(self) -> None:
        """Close the upstream response. Safe to call more than once."""
        ...


class Provider(Protocol):
    """Async upstream chat-completions provider."""

    name: str

    async def chat(self, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Perform a non-streaming chat completion and return the JSON body."""
        ...

    def open_stream(self, model_id: str, payload: dict[str, Any]) -> Awaitable[UpstreamStream]:
        """Open a streaming chat completion; a non-2xx status raises ProviderError first.

        The caller owns the returned stream and must ``aclose()`` it.
        """
        ...

    def stream(
        self, model_id: str, payload: dict[str, Any]
    ) -> AbstractAsyncContextManager[AsyncIterator[dict[str, Any]]]:
        """Open a streaming chat completion yielding parsed SSE chunks."""
        ...

    async def aclose(self) -> None:
        """Release underlying resources (HTTP client)."""
        ...
