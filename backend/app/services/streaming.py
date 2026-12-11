"""Server-sent-events encoding and relay of an opened upstream stream."""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from app.providers.base import ProviderError
from app.routing.types import StreamHandle
from app.services.sanitize import sanitize_chunk

logger = logging.getLogger(__name__)

SSE_DONE = b"data: [DONE]\n\n"


def sse_event(data: dict[str, Any]) -> bytes:
    """Encode ``data`` as a single compact SSE ``data:`` event."""
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return f"data: {payload}\n\n".encode()


async def stream_chunks(
    handle: StreamHandle, alias: str, include_usage: bool, request_id: str
) -> AsyncIterator[bytes]:
    """Relay sanitized SSE events for ``handle``, always ending with ``[DONE]``.

    A mid-stream upstream error or ProviderError ends the stream early (logged only).
    The upstream is closed on every exit path, including client-disconnect cancellation.
    """
    try:
        first = sanitize_chunk(handle.first_chunk, alias, include_usage)
        if first is not None:
            yield sse_event(first)
        try:
            async for chunk in handle.upstream.chunks:
                if "error" in chunk:
                    _log_stream_failure(request_id, handle, "upstream error chunk")
                    break
                sanitized = sanitize_chunk(chunk, alias, include_usage)
                if sanitized is not None:
                    yield sse_event(sanitized)
        except ProviderError as err:
            _log_stream_failure(request_id, handle, str(err))
        yield SSE_DONE
    finally:
        await handle.upstream.aclose()


def _log_stream_failure(request_id: str, handle: StreamHandle, reason: str) -> None:
    logger.warning(
        "upstream stream ended early: request_id=%s deployment=%s reason=%s",
        request_id,
        handle.deployment.name,
        reason,
    )
