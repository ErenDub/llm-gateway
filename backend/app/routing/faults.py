"""Fault injection for upstream deployments.

Faults are for demos and testing. They are held in memory, per process, so they are lost on
restart and not shared between workers. An injected fault raises a real ``ProviderError``, so
retry rules, fallback and recording behave exactly as for real failures.
"""

import asyncio
import logging
from dataclasses import dataclass, replace

from app.catalog.models import Deployment
from app.providers.base import ProviderError

logger = logging.getLogger(__name__)

MIN_STATUS = 400
MAX_STATUS = 599
MAX_DELAY_MS = 30_000


@dataclass(frozen=True, slots=True)
class Fault:
    """A failure to inject: either an HTTP error status or a timeout."""

    status_code: int | None
    timeout: bool = False
    delay_ms: int = 0
    times: int | None = None  # None = until removed

    def __post_init__(self) -> None:
        if (self.status_code is None) != self.timeout:
            raise ValueError("exactly one of status_code or timeout=True is required")
        if self.status_code is not None and not MIN_STATUS <= self.status_code <= MAX_STATUS:
            raise ValueError(f"status_code must be between {MIN_STATUS} and {MAX_STATUS}")
        if not 0 <= self.delay_ms <= MAX_DELAY_MS:
            raise ValueError(f"delay_ms must be between 0 and {MAX_DELAY_MS}")
        if self.times is not None and self.times < 1:
            raise ValueError("times must be at least 1")


class FaultInjector:
    """In-memory registry of active faults, keyed by deployment name (single process)."""

    def __init__(self) -> None:
        self._faults: dict[str, Fault] = {}

    def set(self, deployment: str, fault: Fault) -> None:
        """Activate a fault for a deployment, replacing any existing one."""
        self._faults[deployment] = fault

    def remove(self, deployment: str) -> bool:
        """Remove a deployment's fault; return False if none was active."""
        return self._faults.pop(deployment, None) is not None

    def clear(self) -> None:
        """Remove all faults."""
        self._faults.clear()

    def list(self) -> dict[str, Fault]:
        """Return a snapshot of active faults; ``times`` is the number of uses remaining."""
        return dict(self._faults)

    async def check(self, deployment: Deployment, request_id: str) -> None:
        """Raise the deployment's active fault as a ProviderError, or return if there is none."""
        fault = self._faults.get(deployment.name)
        if fault is None:
            return
        # Claim the use before sleeping, so concurrent requests cannot exceed `times`.
        self._consume(deployment.name, fault)
        await asyncio.sleep(fault.delay_ms / 1000)
        logger.warning(
            "fault injected: request_id=%s deployment=%s fault=%s",
            request_id,
            deployment.name,
            fault,
        )
        detail = "timeout" if fault.timeout else f"status {fault.status_code}"
        raise ProviderError(
            provider=deployment.provider,
            kind="timeout" if fault.timeout else "http",
            message=f"injected: {detail}",
            status_code=fault.status_code,
        )

    def _consume(self, deployment: str, fault: Fault) -> None:
        """Count one use of a limited fault, removing it after the last one."""
        if fault.times is None:
            return
        if fault.times == 1:
            del self._faults[deployment]
        else:
            self._faults[deployment] = replace(fault, times=fault.times - 1)
