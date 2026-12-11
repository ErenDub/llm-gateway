"""Gateway-side fallback across the deployments of a model alias."""

import logging
from typing import Any

from app.catalog import Catalog
from app.catalog.models import Deployment, ModelAlias
from app.providers.base import ProviderError
from app.providers.registry import ProviderRegistry
from app.routing.types import Attempt, RouteResult, RoutingFailed, elapsed_ms, start_timer

logger = logging.getLogger(__name__)

# Upstream routing params are never forwarded: fallback is implemented in the gateway.
FORBIDDEN_UPSTREAM_FIELDS = ("models", "route")


def _upstream_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Copy the payload without any upstream-side routing fields."""
    # Deliberate defence in depth on top of the request schema's field allowlist.
    return {k: v for k, v in payload.items() if k not in FORBIDDEN_UPSTREAM_FIELDS}


def _ok_attempt(attempt_no: int, deployment: Deployment, latency_ms: int) -> Attempt:
    return Attempt(
        attempt_no=attempt_no,
        deployment=deployment.name,
        provider=deployment.provider,
        model_id=deployment.model_id,
        ok=True,
        status_code=None,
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

    def __init__(self, catalog: Catalog, providers: ProviderRegistry) -> None:
        self._catalog = catalog
        self._providers = providers

    def _candidates(self, alias: ModelAlias) -> list[Deployment]:
        # Single place to filter deployments later (e.g. circuit breaker).
        return list(alias.deployments)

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
