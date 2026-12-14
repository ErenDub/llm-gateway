"""Gateway-side fallback across the deployments of a model alias."""

import logging
from typing import Any

from app.catalog import Catalog
from app.catalog.models import Deployment, ModelAlias
from app.providers.base import Provider, ProviderError, UpstreamStream
from app.providers.registry import ProviderRegistry
from app.routing.faults import Fault, FaultInjector
from app.routing.midstream import MidStreamFaultStream
from app.routing.types import (
    Attempt,
    RouteResult,
    RoutingFailed,
    StreamHandle,
    elapsed_ms,
    start_timer,
)

logger = logging.getLogger(__name__)

# Upstream routing params are never forwarded: fallback is implemented in the gateway.
FORBIDDEN_UPSTREAM_FIELDS = ("models", "route")
BAD_GATEWAY = 502
HTTP_OK = 200


def _upstream_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Copy the payload without any upstream-side routing fields."""
    # Deliberate defence in depth on top of the request schema's field allowlist.
    return {k: v for k, v in payload.items() if k not in FORBIDDEN_UPSTREAM_FIELDS}


def _empty_stream_error(provider: str) -> ProviderError:
    """Non-retryable 502, like a malformed (non-JSON) upstream body."""
    error = ProviderError(
        provider=provider,
        kind="http",
        message="Empty stream from upstream",
        status_code=BAD_GATEWAY,
    )
    error.retryable = False
    return error


def chunk_error(provider: str, chunk: dict[str, Any]) -> ProviderError | None:
    """Convert an upstream ``{"error": ...}`` chunk into a ProviderError."""
    if "error" not in chunk:
        return None
    detail = chunk["error"]
    code = detail.get("code") if isinstance(detail, dict) else None
    message = detail.get("message") if isinstance(detail, dict) else None
    status = code if isinstance(code, int) and not isinstance(code, bool) else BAD_GATEWAY
    return ProviderError(
        provider=provider,
        kind="http",
        message=message if isinstance(message, str) else "Upstream stream error",
        status_code=status,
    )


def _ok_attempt(attempt_no: int, deployment: Deployment, latency_ms: int) -> Attempt:
    return Attempt(
        attempt_no=attempt_no,
        deployment=deployment.name,
        provider=deployment.provider,
        model_id=deployment.model_id,
        ok=True,
        status_code=HTTP_OK,
        error_kind=None,
        error_message=None,
        latency_ms=latency_ms,
    )


def _failed_attempt(
    attempt_no: int, deployment: Deployment, err: ProviderError, latency_ms: int
) -> Attempt:
    return Attempt(
        attempt_no=attempt_no,
        deployment=deployment.name,
        provider=deployment.provider,
        model_id=deployment.model_id,
        ok=False,
        status_code=err.status_code,
        error_kind=err.kind,
        error_message=err.message,
        latency_ms=latency_ms,
    )


class Router:
    """Tries an alias's deployments in order, falling back on retryable errors."""

    def __init__(
        self,
        catalog: Catalog,
        providers: ProviderRegistry,
        faults: FaultInjector | None = None,
    ) -> None:
        self._catalog = catalog
        self._providers = providers
        self.faults = faults

    def _candidates(self, alias: ModelAlias) -> list[Deployment]:
        # Single place to filter deployments later (e.g. circuit breaker).
        return list(alias.deployments)

    async def _check_fault(
        self, deployment: Deployment, request_id: str, *, streaming: bool = False
    ) -> Fault | None:
        """Raise the deployment's injected ProviderError, or return its mid-stream fault."""
        if self.faults is None:
            return None
        return await self.faults.check(deployment, request_id, streaming=streaming)

    async def chat(self, alias: str, payload: dict[str, Any], request_id: str) -> RouteResult:
        """Run a non-streaming completion; raise RoutingFailed if no deployment serves it.

        Unknown aliases raise model_not_found before any upstream attempt.
        """
        model_alias = self._catalog.get(alias)
        body = _upstream_payload(payload)
        attempts: list[Attempt] = []
        last_error: ProviderError | None = None
        for attempt_no, deployment in enumerate(self._candidates(model_alias), start=1):
            provider = self._providers.get(deployment.provider)
            started = start_timer()
            try:
                await self._check_fault(deployment, request_id)
                response = await provider.chat(deployment.model_id, body)
            except ProviderError as err:
                attempts.append(_failed_attempt(attempt_no, deployment, err, elapsed_ms(started)))
                if not err.retryable:
                    raise RoutingFailed(err, tuple(attempts)) from err
                self._log_fallback(request_id, deployment, err)
                last_error = err
                continue
            attempts.append(_ok_attempt(attempt_no, deployment, elapsed_ms(started)))
            return RouteResult(response=response, deployment=deployment, attempts=tuple(attempts))
        # Catalog validation guarantees at least one deployment per alias.
        assert last_error is not None
        raise RoutingFailed(last_error, tuple(attempts)) from last_error

    async def open_stream(
        self, alias: str, payload: dict[str, Any], request_id: str
    ) -> StreamHandle:
        """Open a streaming completion and read its first chunk, falling back before any output.

        Unknown aliases raise model_not_found before any upstream attempt. The returned
        handle's upstream is left open; the caller must close it.
        """
        model_alias = self._catalog.get(alias)
        body = _upstream_payload(payload)
        body["stream"] = True
        body["stream_options"] = {"include_usage": True}
        attempts: list[Attempt] = []
        last_error: ProviderError | None = None
        for attempt_no, deployment in enumerate(self._candidates(model_alias), start=1):
            provider = self._providers.get(deployment.provider)
            started = start_timer()
            try:
                fault = await self._check_fault(deployment, request_id, streaming=True)
                upstream, first_chunk = await self._open_first_chunk(
                    provider, deployment, body, fault
                )
            except ProviderError as err:
                attempts.append(_failed_attempt(attempt_no, deployment, err, elapsed_ms(started)))
                if not err.retryable:
                    raise RoutingFailed(err, tuple(attempts)) from err
                self._log_fallback(request_id, deployment, err)
                last_error = err
                continue
            first_chunk_at = start_timer()
            attempts.append(_ok_attempt(attempt_no, deployment, elapsed_ms(started)))
            return StreamHandle(
                deployment=deployment,
                attempts=tuple(attempts),
                first_chunk=first_chunk,
                first_chunk_at=first_chunk_at,
                upstream=upstream,
            )
        # Catalog validation guarantees at least one deployment per alias.
        assert last_error is not None
        raise RoutingFailed(last_error, tuple(attempts)) from last_error

    @staticmethod
    async def _open_first_chunk(
        provider: Provider,
        deployment: Deployment,
        body: dict[str, Any],
        fault: Fault | None,
    ) -> tuple[UpstreamStream, dict[str, Any]]:
        """Open the upstream and read its first chunk; close it again on any failure.

        A mid-stream ``fault`` wraps the upstream first, so the first chunk counts towards it.
        """
        upstream = await provider.open_stream(deployment.model_id, body)
        if fault is not None and fault.after_chunks is not None:
            upstream = MidStreamFaultStream(upstream, provider.name, fault.after_chunks, fault)
        try:
            try:
                first_chunk = await anext(upstream.chunks)
            except StopAsyncIteration:
                raise _empty_stream_error(provider.name) from None
            error = chunk_error(provider.name, first_chunk)
            if error is not None:
                raise error
        except BaseException:
            await upstream.aclose()
            raise
        return upstream, first_chunk

    @staticmethod
    def _log_fallback(request_id: str, deployment: Deployment, err: ProviderError) -> None:
        logger.warning(
            "upstream attempt failed, trying next deployment: request_id=%s deployment=%s "
            "status_code=%s kind=%s",
            request_id,
            deployment.name,
            err.status_code,
            err.kind,
        )
