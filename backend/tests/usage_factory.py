"""Seed request log rows directly, with explicit timestamps."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey, RequestAttempt, RequestLog


@dataclass(frozen=True)
class SeedAttempt:
    """One upstream attempt; the defaults describe a success."""

    deployment: str = "test-deployment"
    provider: str = "test-provider"
    model_id: str = "test-vendor/test-model"
    status_code: int | None = 200
    error: str | None = None
    latency_ms: int = 1
    attempt_no: int | None = None  # None: position in the list


async def add_request(
    db_session: AsyncSession,
    *,
    api_key: ApiKey,
    alias: str,
    created_at: datetime,
    status_code: int = 200,
    error_type: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost: str = "0",
    stream: bool = False,
    cancelled: bool = False,
    final_deployment: str | None = None,
    attempts: Sequence[SeedAttempt] = (),
) -> RequestLog:
    """Insert a request and its attempts, inserted in the given order."""
    request = RequestLog(
        api_key_id=api_key.id,
        alias=alias,
        created_at=created_at,
        status_code=status_code,
        error_type=error_type,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost=Decimal(cost),
        stream=stream,
        cancelled=cancelled,
        final_deployment=final_deployment,
        latency_ms=1,
        attempts=[
            RequestAttempt(
                attempt_no=number if attempt.attempt_no is None else attempt.attempt_no,
                deployment=attempt.deployment,
                provider=attempt.provider,
                model_id=attempt.model_id,
                status_code=attempt.status_code,
                error=attempt.error,
                latency_ms=attempt.latency_ms,
                created_at=created_at,
            )
            for number, attempt in enumerate(attempts, start=1)
        ],
    )
    db_session.add(request)
    await db_session.commit()
    return request
