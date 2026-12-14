"""Injected mid-stream failures: cut a real upstream stream after some chunks."""

from collections.abc import AsyncGenerator, AsyncIterator
from typing import Any

from app.providers.base import ProviderError, UpstreamStream
from app.routing.faults import Fault

DEFAULT_ERROR_CODE = 502


class MidStreamFaultStream:
    """UpstreamStream that relays ``after_chunks`` chunks of ``upstream``, then fails.

    A status fault yields an upstream-style ``{"error": ...}`` chunk and a timeout fault
    raises the read-timeout ProviderError. A stream shorter than ``after_chunks`` is
    relayed unchanged.
    """

    def __init__(
        self, upstream: UpstreamStream, provider: str, after_chunks: int, fault: Fault
    ) -> None:
        self._upstream = upstream
        self._provider = provider
        self._after_chunks = after_chunks
        self._fault = fault
        self._chunks = self._relay()

    @property
    def chunks(self) -> AsyncIterator[dict[str, Any]]:
        """The upstream chunks, cut short by the fault."""
        return self._chunks

    @property
    def done_seen(self) -> bool:
        """Whether the real upstream ended its stream with ``[DONE]``."""
        return self._upstream.done_seen

    async def aclose(self) -> None:
        """Close the relay and the real upstream."""
        try:
            await self._chunks.aclose()
        finally:
            await self._upstream.aclose()

    async def _relay(self) -> AsyncGenerator[dict[str, Any]]:
        forwarded = 0
        async for chunk in self._upstream.chunks:
            yield chunk
            forwarded += 1
            # Fail before reading on, so it fires even if this was the last chunk.
            if forwarded == self._after_chunks:
                yield self._failure()
                return

    def _failure(self) -> dict[str, Any]:
        """Return the error chunk to yield, or raise for a timeout fault."""
        if self._fault.timeout:
            raise ProviderError(
                provider=self._provider,
                kind="timeout",
                message=f"injected: timeout after {self._after_chunks} chunks",
            )
        message = f"injected: mid-stream failure after {self._after_chunks} chunks"
        code = self._fault.status_code or DEFAULT_ERROR_CODE
        return {"error": {"code": code, "message": message}}
