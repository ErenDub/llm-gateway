"""Value types describing the outcome of routing a request across deployments."""

import time
from dataclasses import dataclass
from typing import Any

from app.catalog.models import Deployment
from app.providers.base import ProviderError, UpstreamStream


@dataclass(frozen=True, slots=True)
class Attempt:
    """One upstream call made while serving a request."""

    attempt_no: int  # 1-based
    deployment: str
    provider: str
    model_id: str
    ok: bool
    status_code: int | None
    error_kind: str | None
    error_message: str | None
    latency_ms: int


@dataclass(frozen=True, slots=True)
class RouteResult:
    """Successful routing outcome: upstream body, serving deployment, and all attempts."""

    response: dict[str, Any]
    deployment: Deployment
    attempts: tuple[Attempt, ...]


@dataclass(frozen=True, slots=True)
class StreamHandle:
    """Successful streaming outcome: an open upstream whose first chunk is already read.

    The caller owns ``upstream`` and must ``aclose()`` it.
    """

    deployment: Deployment
    attempts: tuple[Attempt, ...]
    first_chunk: dict[str, Any]
    first_chunk_at: float  # perf_counter when the first chunk was read
    upstream: UpstreamStream


class RoutingFailed(Exception):
    """Every eligible attempt failed (or a non-retryable error stopped routing)."""

    def __init__(self, error: ProviderError, attempts: tuple[Attempt, ...]) -> None:
        super().__init__(str(error))
        self.error = error
        self.attempts = attempts


def start_timer() -> float:
    """Return a monotonic start mark for latency measurement."""
    return time.perf_counter()


def elapsed_ms(started: float) -> int:
    """Return milliseconds elapsed since ``started`` (from ``start_timer``), rounded to int."""
    return round((time.perf_counter() - started) * 1000)
