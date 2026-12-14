"""Persist the outcome, token usage and cost of a gateway request."""

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.pricing import cost_for_deployment
from app.catalog.models import Deployment
from app.db.models import RequestAttempt, RequestLog
from app.routing.types import Attempt

logger = logging.getLogger(__name__)

ALIAS_MAX_LEN = 200  # RequestLog.alias is String(200)
ERROR_MESSAGE_MAX_LEN = 1000


@dataclass(frozen=True, slots=True)
class UsageRecord:
    """Everything needed to log one client request and its upstream attempts."""

    request_id: UUID
    api_key_id: UUID
    alias: str
    stream: bool
    status_code: int
    final_deployment: Deployment | None
    error_type: str | None
    error_message: str | None
    input_tokens: int
    output_tokens: int
    latency_ms: int
    attempts: tuple[Attempt, ...]
    ttft_ms: int | None = None
    cancelled: bool = False  # the client disconnected before the stream finished
    usage_estimated: bool = False  # the tokens are local estimates, not upstream usage


def _truncate(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[:limit]


def _truncate_optional(value: str | None, limit: int) -> str | None:
    return None if value is None else _truncate(value, limit)


def _token_count(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def parse_usage(usage: object) -> tuple[int, int] | None:
    """Return ``(prompt_tokens, completion_tokens)`` of a ``usage`` object, or None.

    None if it is not an object, or if either field is missing, not a non-negative int,
    or a bool.
    """
    if not isinstance(usage, dict):
        return None
    prompt = _token_count(usage.get("prompt_tokens"))
    completion = _token_count(usage.get("completion_tokens"))
    if prompt is None or completion is None:
        return None
    return prompt, completion


def usage_from_response(body: dict[str, Any]) -> tuple[int, int]:
    """Return the token counts of an upstream body, or ``(0, 0)`` if it has no usable usage."""
    return parse_usage(body.get("usage")) or (0, 0)


def _attempt_error(attempt: Attempt) -> str | None:
    if attempt.error_kind is None and attempt.error_message is None:
        return None
    text = f"{attempt.error_kind or 'error'}: {attempt.error_message or ''}"
    return _truncate(text, ERROR_MESSAGE_MAX_LEN)


def _build_attempt_row(request_id: UUID, attempt: Attempt) -> RequestAttempt:
    return RequestAttempt(
        request_id=request_id,
        attempt_no=attempt.attempt_no,
        deployment=attempt.deployment,
        provider=attempt.provider,
        model_id=attempt.model_id,
        status_code=attempt.status_code,
        error=_attempt_error(attempt),
        latency_ms=attempt.latency_ms,
    )


def _build_request_row(record: UsageRecord) -> RequestLog:
    deployment = record.final_deployment
    cost = (
        cost_for_deployment(deployment, record.input_tokens, record.output_tokens)
        if deployment is not None
        else Decimal("0")
    )
    return RequestLog(
        id=record.request_id,
        api_key_id=record.api_key_id,
        alias=_truncate(record.alias, ALIAS_MAX_LEN),
        final_deployment=deployment.name if deployment is not None else None,
        provider=deployment.provider if deployment is not None else None,
        stream=record.stream,
        status_code=record.status_code,
        error_type=record.error_type,
        error_message=_truncate_optional(record.error_message, ERROR_MESSAGE_MAX_LEN),
        input_tokens=record.input_tokens,
        output_tokens=record.output_tokens,
        cost=cost,
        latency_ms=record.latency_ms,
        ttft_ms=record.ttft_ms,
        cancelled=record.cancelled,
        usage_estimated=record.usage_estimated,
    )


async def record_usage(session: AsyncSession, record: UsageRecord) -> None:
    """Insert the request row and one row per upstream attempt, in a single commit."""
    session.add(_build_request_row(record))
    session.add_all(_build_attempt_row(record.request_id, a) for a in record.attempts)
    await session.commit()


async def safe_record_usage(session: AsyncSession, record: UsageRecord) -> None:
    """Record usage, but never let a logging failure break the client response.

    Fail-open trade-off: the client has already been served (or has already
    received its error), so an outage or bug in usage persistence must not turn a
    successful completion into a 500 or abort a stream. The cost of this choice is
    that a failed write silently loses that request's usage and cost from
    accounting; the failure is logged at ERROR with the request id so it can be
    detected, alerted on, and reconciled.
    """
    try:
        await record_usage(session, record)
    except Exception:
        logger.exception("failed to record usage for request %s", record.request_id)
        await _safe_rollback(session, record.request_id)


async def _safe_rollback(session: AsyncSession, request_id: UUID) -> None:
    try:
        await session.rollback()
    except Exception:
        logger.exception("rollback after usage failure also failed for request %s", request_id)
