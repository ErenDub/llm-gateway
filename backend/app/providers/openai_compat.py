"""Provider for any OpenAI-compatible chat-completions API (e.g. KodikRouter)."""

import logging
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager
from typing import Any

import httpx

from app.providers.base import ProviderError
from app.providers.sse import iter_sse_json

logger = logging.getLogger(__name__)

CHAT_PATH = "/chat/completions"
MAX_ERROR_MESSAGE_LEN = 500
WRITE_TIMEOUT = 10.0
POOL_TIMEOUT = 5.0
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
        for field in STRIPPED_FIELDS:
            body.pop(field, None)
        return body

    async def chat(self, model_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Perform a non-streaming chat completion and return the JSON body."""
        body = self._build_payload(model_id, payload)
        body["stream"] = False
        body.pop("stream_options", None)
        started = time.perf_counter()
        try:
            response = await self._client.post(CHAT_PATH, json=body)
        except httpx.TransportError as exc:
            raise self._map_error(exc) from exc
        self._log_response(model_id, response.status_code, started)
        if not response.is_success:
            raise self._map_error(response)
        result: dict[str, Any] = response.json()
        return result

    @asynccontextmanager
    async def stream(
        self, model_id: str, payload: dict[str, Any]
    ) -> AsyncIterator[AsyncIterator[dict[str, Any]]]:
        """Open a streaming chat completion and yield an iterator of parsed SSE chunks.

        A non-2xx status is raised as ProviderError before anything is yielded.
        Transport errors while opening or iterating are mapped to ProviderError.
        The upstream response is closed when the context exits.
        """
        body = self._build_payload(model_id, payload)
        body["stream"] = True
        started = time.perf_counter()
        try:
            async with self._client.stream("POST", CHAT_PATH, json=body) as response:
                self._log_response(model_id, response.status_code, started)
                if not response.is_success:
                    await response.aread()
                    raise self._map_error(response)
                async with aclosing(self._iter_chunks(response)) as chunks:
                    yield chunks
        except httpx.TransportError as exc:
            raise self._map_error(exc) from exc

    async def _iter_chunks(self, response: httpx.Response) -> AsyncGenerator[dict[str, Any]]:
        """Parse SSE chunks, mapping transport errors raised mid-stream to ProviderError."""
        try:
            async for chunk in iter_sse_json(response.aiter_lines()):
                yield chunk
        except httpx.TransportError as exc:
            raise self._map_error(exc) from exc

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

    def _map_error(self, error: httpx.TransportError | httpx.Response) -> ProviderError:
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
        return ProviderError(
            provider=self.name,
            kind="connection",
            message=f"upstream connection error: {type(error).__name__}",
        )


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
