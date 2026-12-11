"""Provider for any OpenAI-compatible chat-completions API (e.g. KodikRouter)."""

import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import AsyncExitStack, aclosing, asynccontextmanager
from typing import Any

import httpx

from app.providers.base import ProviderError
from app.providers.sse import SSEDecodeError, iter_sse_json

logger = logging.getLogger(__name__)

CHAT_PATH = "/chat/completions"
MAX_ERROR_MESSAGE_LEN = 500
WRITE_TIMEOUT = 10.0
POOL_TIMEOUT = 5.0
BAD_GATEWAY = 502
UNAUTHORIZED = 401
MISSING_API_KEY_MESSAGE = "Upstream API key is not configured"
# Upstream routing params are never forwarded: fallback is implemented in the gateway.
STRIPPED_FIELDS = ("models", "route")


class OpenAICompatibleProvider:
    """Calls an OpenAI-compatible upstream over a single shared async HTTP client."""

    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str,
        connect_timeout: float,
        read_timeout: float,
    ) -> None:
        self.name = name
        self._has_api_key = bool(api_key)
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(
                connect=connect_timeout,
                read=read_timeout,
                write=WRITE_TIMEOUT,
                pool=POOL_TIMEOUT,
            ),
        )

    def _build_payload(self, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = dict(payload)
        body["model"] = model_id
        # Deliberate defence in depth on top of the request schema's field allowlist.
        for field in STRIPPED_FIELDS:
            body.pop(field, None)
        return body

    async def chat(self, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Perform a non-streaming chat completion and return the JSON body."""
        self._ensure_api_key()
        body = self._build_payload(model_id, payload)
        body["stream"] = False
        body.pop("stream_options", None)
        started = time.perf_counter()
        try:
            response = await self._client.post(CHAT_PATH, json=body)
        except httpx.HTTPError as exc:
            raise self._map_error(exc) from exc
        self._log_response(model_id, response.status_code, started)
        if not response.is_success:
            raise self._map_error(response)
        try:
            result: dict[str, Any] = response.json()
        except ValueError as exc:
            raise self._bad_gateway("Malformed JSON from upstream") from exc
        return result

    @asynccontextmanager
    async def stream(
        self, model_id: str, payload: dict[str, Any]
    ) -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
        """Open a streaming chat completion and yield an iterator of parsed SSE chunks.

        A non-2xx status is raised as ProviderError before anything is yielded.
        HTTP errors while opening, checking the status or iterating are mapped to
        ProviderError; exceptions raised by the caller's own code are left untouched.
        The upstream response is closed when the context exits.
        """
        self._ensure_api_key()
        body = self._build_payload(model_id, payload)
        body["stream"] = True
        started = time.perf_counter()
        async with AsyncExitStack() as stack:
            response = await self._open_stream(stack, body)
            self._log_response(model_id, response.status_code, started)
            await self._raise_for_stream_status(response)
            chunks = await stack.enter_async_context(aclosing(self._iter_chunks(response)))
            yield chunks

    def _ensure_api_key(self) -> None:
        """Fail without sending a request when no upstream API key is configured.

        Status 401 is not retryable, so the gateway reports an auth error after one attempt.
        """
        if not self._has_api_key:
            raise ProviderError(
                provider=self.name,
                kind="http",
                message=MISSING_API_KEY_MESSAGE,
                status_code=UNAUTHORIZED,
            )

    async def _open_stream(self, stack: AsyncExitStack, body: dict[str, Any]) -> httpx.Response:
        """Send the streaming request, registering the response for closing on ``stack``."""
        try:
            return await stack.enter_async_context(
                self._client.stream("POST", CHAT_PATH, json=body)
            )
        except httpx.HTTPError as exc:
            raise self._map_error(exc) from exc

    async def _raise_for_stream_status(self, response: httpx.Response) -> None:
        """Raise ProviderError for a non-2xx streaming response, reading its error body."""
        if response.is_success:
            return
        try:
            await response.aread()
        except httpx.HTTPError as exc:
            raise self._map_error(exc) from exc
        raise self._map_error(response)

    async def _iter_chunks(self, response: httpx.Response) -> AsyncGenerator[dict[str, Any]]:
        """Parse SSE chunks, mapping mid-stream HTTP and parse errors to ProviderError."""
        try:
            async for chunk in iter_sse_json(response.aiter_lines()):
                yield chunk
        except httpx.HTTPError as exc:
            raise self._map_error(exc) from exc
        except SSEDecodeError as exc:
            raise self._bad_gateway("Malformed stream chunk from upstream") from exc

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.aclose()

    def _log_response(self, model_id: str, status_code: int, started: float) -> None:
        latency_ms = (time.perf_counter() - started) * 1000
        logger.debug(
            "upstream %s model=%s status=%d latency_ms=%.1f",
            self.name,
            model_id,
            status_code,
            latency_ms,
        )

    def _map_error(self, error: httpx.HTTPError | httpx.Response) -> ProviderError:
        """Translate an httpx exception or a non-2xx response into a ProviderError."""
        if isinstance(error, httpx.Response):
            return ProviderError(
                provider=self.name,
                kind="http",
                message=_error_message(error),
                status_code=error.status_code,
            )
        # TimeoutException subclasses TransportError, so it must be checked first.
        if isinstance(error, httpx.TimeoutException):
            return ProviderError(
                provider=self.name,
                kind="timeout",
                message=f"upstream timeout: {type(error).__name__}",
            )
        # LocalProtocolError (also a TransportError) means our own outgoing request is
        # invalid, e.g. an illegal header value: retrying another deployment cannot help.
        if isinstance(error, httpx.LocalProtocolError):
            return self._bad_gateway("Invalid upstream request")
        if isinstance(error, httpx.TransportError):
            return ProviderError(
                provider=self.name,
                kind="connection",
                message=f"upstream connection error: {type(error).__name__}",
            )
        return self._bad_gateway(f"upstream HTTP error: {type(error).__name__}")

    def _bad_gateway(self, message: str) -> ProviderError:
        """Build a non-retryable 502 for a broken upstream response (not a transient failure).

        Status 502 alone would be retryable, so the flag is overridden explicitly.
        """
        error = ProviderError(
            provider=self.name, kind="http", message=message, status_code=BAD_GATEWAY
        )
        error.retryable = False
        return error


def _error_message(response: httpx.Response) -> str:
    """Extract body["error"]["message"] if present, else the raw text, truncated."""
    message = response.text
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            message = error["message"]
    return message[:MAX_ERROR_MESSAGE_LEN]
