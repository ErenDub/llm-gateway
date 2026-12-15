"""Server-sent-events encoding and relay of an opened upstream stream."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Coroutine, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from app.api.deps import AuthenticatedKey
from app.api.errors import gateway_error_from_provider
from app.providers.base import ProviderError
from app.routing.router import chunk_error
from app.routing.types import StreamHandle, elapsed_ms
from app.schemas.errors import ErrorDetail, ErrorResponse
from app.services.sanitize import hide_model_id, sanitize_chunk
from app.usage import UsageRecord, parse_usage, safe_record_usage
from app.usage.estimate import estimate_input_tokens, estimate_output_tokens

logger = logging.getLogger(__name__)

SSE_DONE = b"data: [DONE]\n\n"
STREAM_INTERRUPTED = "stream_interrupted"
MISSING_DONE_MESSAGE = "upstream stream ended without [DONE]"
MID_STREAM_PREFIX = "The upstream failed mid-stream: "
UPSTREAM_STREAM_ERROR = "upstream_stream_error"
UPSTREAM_STREAM_TRUNCATED = "upstream_stream_truncated"
SERVER_ERROR = "server_error"

# The event loop only holds weak references to tasks, so keep pending writes alive here.
_pending_writes: set[asyncio.Task[None]] = set()


@dataclass(slots=True)
class StreamStats:
    """What was observed while relaying one stream; filled in by ``stream_chunks``."""

    started_at: float  # perf_counter at request start
    first_chunk_at: float | None = None
    usage: dict[str, Any] | None = None  # last raw upstream usage seen
    forwarded_text: list[str] = field(default_factory=list)  # delta contents sent to the client
    error_code: str | None = None  # set together with error_message
    error_message: str | None = None
    cancelled: bool = False
    finish_seen: bool = False  # some chunk carried a finish_reason
    completed: bool = False  # the upstream ended normally

    def ttft_ms(self) -> int | None:
        """Milliseconds from request start to the first upstream chunk, None if unknown."""
        if self.first_chunk_at is None:
            return None
        return round((self.first_chunk_at - self.started_at) * 1000)

    def latency_ms(self) -> int:
        """Milliseconds from request start until now; call once the stream has ended."""
        return elapsed_ms(self.started_at)


def sse_event(data: dict[str, Any]) -> bytes:
    """Encode ``data`` as a single compact SSE ``data:`` event."""
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    return f"data: {payload}\n\n".encode()


def _fail(
    stats: StreamStats,
    handle: StreamHandle,
    alias: str,
    message: str,
    type: str,
    code: str | None,
) -> bytes:
    """Note the stream as interrupted and return the event telling the client.

    Noted before the event is sent, so it holds even if the client leaves on receiving it.
    """
    stats.error_code, stats.error_message = code or type, message
    message = hide_model_id(message, handle.deployment.model_id, alias)
    detail = ErrorDetail(message=f"{MID_STREAM_PREFIX}{message}", type=type, code=code)
    return sse_event(ErrorResponse(error=detail).model_dump())


def _events(chunk: dict[str, Any], alias: str, include_usage: bool) -> list[bytes]:
    """The SSE events to send for one upstream chunk."""
    return [sse_event(data) for data in sanitize_chunk(chunk, alias, include_usage)]


async def stream_chunks(
    handle: StreamHandle,
    alias: str,
    include_usage: bool,
    request_id: str,
    stats: StreamStats,
    session_factory: async_sessionmaker[AsyncSession],
    api_key: AuthenticatedKey,
    messages: list[dict[str, Any]],
) -> AsyncGenerator[bytes, None]:
    """Relay sanitized SSE events for ``handle``, always ending with ``[DONE]``.

    A mid-stream upstream error or ProviderError ends the stream early, and an upstream
    that stops with neither a finish_reason nor ``[DONE]`` counts as interrupted too.
    Each of these sends one error event before ``[DONE]``; there is no fallback, as output
    has already started. A cancelled stream sends none: the client is gone.

    The outcome is noted in ``stats``. An interrupted stream without upstream usage is
    recorded with tokens estimated from ``messages`` and the forwarded text; so is a
    cancelled one, which stays ``cancelled`` with no error type. On every exit
    path, including client-disconnect cancellation, the upstream is closed and then usage
    is recorded once. A generator left suspended must be closed for that to happen: serve
    it with ``StreamRelayResponse``.
    """
    stats.first_chunk_at = handle.first_chunk_at
    try:
        _note_chunk(stats, handle.first_chunk)
        _note_forwarded(stats, handle.first_chunk)  # before yielding: a disconnect lands there
        for event in _events(handle.first_chunk, alias, include_usage):
            yield event
        try:
            async for chunk in handle.upstream.chunks:
                _note_chunk(stats, chunk)
                error = chunk_error(handle.deployment.provider, chunk)
                if error is not None:
                    _log_stream_failure(request_id, handle, "upstream error chunk")
                    error_type = gateway_error_from_provider(error).type
                    yield _fail(
                        stats, handle, alias, error.message, error_type, UPSTREAM_STREAM_ERROR
                    )
                    break
                _note_forwarded(stats, chunk)
                for event in _events(chunk, alias, include_usage):
                    yield event
            else:
                if not _note_upstream_end(stats, request_id, handle):
                    yield _fail(
                        stats,
                        handle,
                        alias,
                        MISSING_DONE_MESSAGE,
                        SERVER_ERROR,
                        UPSTREAM_STREAM_TRUNCATED,
                    )
        except ProviderError as err:
            _log_stream_failure(request_id, handle, str(err))
            mapped = gateway_error_from_provider(err)
            yield _fail(stats, handle, alias, err.message, mapped.type, mapped.code)
        yield SSE_DONE
    except (asyncio.CancelledError, GeneratorExit):
        stats.cancelled = True
        raise
    finally:
        try:
            await handle.upstream.aclose()
        finally:
            record = _usage_record(handle, alias, request_id, stats, api_key, messages)
            await _finish_despite_cancel(_write_usage(session_factory, record))


class StreamRelayResponse(StreamingResponse):
    """SSE response that always finishes its ``stream_chunks`` generator.

    Starlette does not close the body iterator when the client disconnects during a
    send, which would leave the upstream open and the usage unrecorded.
    """

    def __init__(
        self,
        relay: AsyncGenerator[bytes, None],
        stats: StreamStats,
        headers: Mapping[str, str],
    ) -> None:
        super().__init__(relay, headers=headers, media_type="text/event-stream")
        self._relay = relay
        self._stats = stats

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await _close_relay(self._relay, self._stats)


async def _close_relay(relay: AsyncGenerator[bytes, None], stats: StreamStats) -> None:
    """Run the relay's cleanup; a no-op if it has already finished."""
    if stats.first_chunk_at is None:
        # Never started, so closing it would skip its ``finally``: advance it first.
        await anext(relay, None)
    await relay.aclose()


def _usage_record(
    handle: StreamHandle,
    alias: str,
    request_id: str,
    stats: StreamStats,
    api_key: AuthenticatedKey,
    messages: list[dict[str, Any]],
) -> UsageRecord:
    """Describe a finished stream; the status is 200 because the response had started."""
    input_tokens, output_tokens, estimated = _token_usage(stats, messages)
    interrupted = stats.error_message is not None
    return UsageRecord(
        request_id=UUID(request_id),
        api_key_id=api_key.id,
        alias=alias,
        stream=True,
        status_code=200,
        final_deployment=handle.deployment,
        error_type=STREAM_INTERRUPTED if interrupted else None,
        error_message=f"{stats.error_code}: {stats.error_message}" if interrupted else None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=stats.latency_ms(),
        attempts=handle.attempts,
        ttft_ms=stats.ttft_ms(),
        cancelled=stats.cancelled,
        usage_estimated=estimated,
    )


def _token_usage(stats: StreamStats, messages: list[dict[str, Any]]) -> tuple[int, int, bool]:
    """``(input, output, estimated)``: upstream usage, else estimates if cut short."""
    usage = parse_usage(stats.usage)
    if usage is not None:
        return *usage, False
    if stats.error_message is None and not stats.cancelled:  # completed
        return 0, 0, False
    output = estimate_output_tokens("".join(stats.forwarded_text))
    return estimate_input_tokens(messages), output, True


async def _write_usage(
    session_factory: async_sessionmaker[AsyncSession], record: UsageRecord
) -> None:
    async with session_factory() as session:
        await safe_record_usage(session, record)


async def _finish_despite_cancel(write: Coroutine[Any, Any, None]) -> None:
    """Await ``write`` as its own task, which carries on if the caller is cancelled."""
    task = asyncio.create_task(write)
    _pending_writes.add(task)
    task.add_done_callback(_pending_writes.discard)
    await asyncio.shield(task)


def _note_chunk(stats: StreamStats, chunk: dict[str, Any]) -> None:
    """Note the latest raw ``usage`` and any finish_reason, before sanitizing."""
    usage = chunk.get("usage")
    if isinstance(usage, dict):
        stats.usage = usage
    if _has_finish_reason(chunk):
        stats.finish_seen = True


def _note_forwarded(stats: StreamStats, chunk: dict[str, Any]) -> None:
    """Collect the delta contents of a chunk that has been sent to the client."""
    choices = chunk.get("choices")
    if not isinstance(choices, list):
        return
    for choice in choices:
        delta = choice.get("delta") if isinstance(choice, dict) else None
        content = delta.get("content") if isinstance(delta, dict) else None
        if isinstance(content, str):
            stats.forwarded_text.append(content)


def _has_finish_reason(chunk: dict[str, Any]) -> bool:
    choices = chunk.get("choices")
    if not isinstance(choices, list):
        return False
    return any(isinstance(c, dict) and c.get("finish_reason") is not None for c in choices)


def _note_upstream_end(stats: StreamStats, request_id: str, handle: StreamHandle) -> bool:
    """Decide whether an upstream that ran out of chunks had actually finished.

    Some providers omit ``[DONE]``, so a finish_reason is enough on its own.
    """
    if handle.upstream.done_seen:
        stats.completed = True
    elif stats.finish_seen:
        stats.completed = True
        logger.warning(
            "upstream stream finished without [DONE]: request_id=%s deployment=%s",
            request_id,
            handle.deployment.name,
        )
    else:
        stats.error_message = MISSING_DONE_MESSAGE
        _log_stream_failure(request_id, handle, MISSING_DONE_MESSAGE)
    return stats.completed


def _log_stream_failure(request_id: str, handle: StreamHandle, reason: str) -> None:
    logger.warning(
        "upstream stream ended early: request_id=%s deployment=%s reason=%s",
        request_id,
        handle.deployment.name,
        reason,
    )
