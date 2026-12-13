"""Read-only queries over the request log."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal, TypeVar, assert_never
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Date,
    Row,
    Select,
    case,
    cast,
    func,
    not_,
    or_,
    select,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey, RequestAttempt, RequestLog
from app.schemas.usage import (
    AttemptItem,
    ProviderStat,
    ProviderStats,
    RequestApiKey,
    RequestDetail,
    RequestItem,
    UsageBucket,
    UsageTotals,
)
from app.usage.filters import UsageFilters, utc_bounds

GroupBy = Literal["day", "model", "key"]
RequestStatus = Literal["ok", "error"]
# Attempt errors are stored as "<kind>: <message>", and a fault can only be one of
# these two kinds (see FaultInjector.check).
INJECTED_ERROR_PREFIXES = ("http: injected:", "timeout: injected:")
SelectT = TypeVar("SelectT", bound=Select[Any])


def is_error_expr() -> ColumnElement[bool]:
    """The one definition of a failed request: every error count must use it."""
    return or_(RequestLog.status_code >= 400, RequestLog.error_type.is_not(None))


def apply_filters(stmt: SelectT, filters: UsageFilters) -> SelectT:
    """Restrict `stmt` to the requests matching the date range, API key and model."""
    start, end = utc_bounds(filters)
    stmt = stmt.where(RequestLog.created_at >= start, RequestLog.created_at < end)
    if filters.api_key_id is not None:
        stmt = stmt.where(RequestLog.api_key_id == filters.api_key_id)
    if filters.model is not None:
        stmt = stmt.where(RequestLog.alias == filters.model)
    return stmt


def _aggregates() -> tuple[ColumnElement[Any], ...]:
    """Columns `requests`, `errors`, `input_tokens`, `output_tokens` and `cost`."""
    errors = func.sum(case((is_error_expr(), 1), else_=0))
    return (
        func.count(RequestLog.id).label("requests"),
        func.coalesce(errors, 0).label("errors"),
        func.coalesce(func.sum(RequestLog.input_tokens), 0).label("input_tokens"),
        func.coalesce(func.sum(RequestLog.output_tokens), 0).label("output_tokens"),
        func.coalesce(func.sum(RequestLog.cost), 0).label("cost"),
    )


async def get_totals(session: AsyncSession, filters: UsageFilters) -> UsageTotals:
    """Totals over all matching requests, computed in one query."""
    row = (await session.execute(apply_filters(select(*_aggregates()), filters))).one()
    return UsageTotals(
        requests=row.requests,
        errors=row.errors,
        error_rate=row.errors / row.requests if row.requests else 0.0,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost=row.cost,
    )


def _bucket(bucket: str, label: str, row: Row[Any]) -> UsageBucket:
    return UsageBucket(
        bucket=bucket,
        label=label,
        requests=row.requests,
        errors=row.errors,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost=row.cost,
    )


def _empty_bucket(day: date) -> UsageBucket:
    return UsageBucket(
        bucket=day.isoformat(),
        label=day.isoformat(),
        requests=0,
        errors=0,
        input_tokens=0,
        output_tokens=0,
        cost=Decimal("0"),
    )


async def _day_series(session: AsyncSession, filters: UsageFilters) -> list[UsageBucket]:
    """One bucket per local day in the range, including days with no requests."""
    # timezone(tz, ts) is the function form of `ts AT TIME ZONE tz`.
    local_time = func.timezone(filters.tz, RequestLog.created_at)
    day = cast(func.date_trunc("day", local_time), Date).label("day")
    # Group by the output name: repeating the expression would bind `tz` a second time,
    # and Postgres would not recognise it as the selected expression.
    stmt = apply_filters(select(day, *_aggregates()), filters).group_by("day")
    rows = (await session.execute(stmt)).all()
    found = {row.day: _bucket(row.day.isoformat(), row.day.isoformat(), row) for row in rows}
    day_count = (filters.date_to - filters.date_from).days + 1
    days = (filters.date_from + timedelta(days=offset) for offset in range(day_count))
    return [found.get(d) or _empty_bucket(d) for d in days]


async def _model_series(session: AsyncSession, filters: UsageFilters) -> list[UsageBucket]:
    """One bucket per model alias, most expensive first."""
    stmt = apply_filters(select(RequestLog.alias, *_aggregates()), filters)
    stmt = stmt.group_by(RequestLog.alias).order_by(
        func.sum(RequestLog.cost).desc(), func.count(RequestLog.id).desc(), RequestLog.alias
    )
    rows = (await session.execute(stmt)).all()
    return [_bucket(row.alias, row.alias, row) for row in rows]


async def _key_series(session: AsyncSession, filters: UsageFilters) -> list[UsageBucket]:
    """One bucket per API key, most expensive first."""
    columns = (ApiKey.id, ApiKey.name, ApiKey.key_prefix)
    stmt = select(*columns, *_aggregates()).join(ApiKey, RequestLog.api_key_id == ApiKey.id)
    stmt = apply_filters(stmt, filters).group_by(*columns)
    stmt = stmt.order_by(func.sum(RequestLog.cost).desc(), ApiKey.name, ApiKey.id)
    rows = (await session.execute(stmt)).all()
    return [_bucket(str(row.id), f"{row.name} · {row.key_prefix}", row) for row in rows]


async def get_series(
    session: AsyncSession, filters: UsageFilters, group_by: GroupBy
) -> list[UsageBucket]:
    """Matching requests broken down by local day, model alias or API key."""
    if group_by == "day":
        return await _day_series(session, filters)
    if group_by == "model":
        return await _model_series(session, filters)
    if group_by == "key":
        return await _key_series(session, filters)
    assert_never(group_by)


def _request_rows() -> Select[Any]:
    """Each request with its key's name and prefix and its number of attempts."""
    attempts_count = (
        select(func.count(RequestAttempt.id))
        .where(RequestAttempt.request_id == RequestLog.id)
        .correlate(RequestLog)
        .scalar_subquery()
    )
    return select(
        RequestLog,
        ApiKey.name.label("key_name"),
        ApiKey.key_prefix.label("key_prefix"),
        attempts_count.label("attempts_count"),
    ).join(ApiKey, RequestLog.api_key_id == ApiKey.id)


def _apply_status(stmt: SelectT, status: RequestStatus | None) -> SelectT:
    if status is None:
        return stmt
    return stmt.where(is_error_expr() if status == "error" else not_(is_error_expr()))


def _request_item(row: Row[Any]) -> RequestItem:
    log: RequestLog = row.RequestLog
    return RequestItem(
        id=log.id,
        created_at=log.created_at,
        api_key=RequestApiKey(id=log.api_key_id, name=row.key_name, prefix=row.key_prefix),
        alias=log.alias,
        final_deployment=log.final_deployment,
        provider=log.provider,
        stream=log.stream,
        status_code=log.status_code,
        error_type=log.error_type,
        error_message=log.error_message,
        input_tokens=log.input_tokens,
        output_tokens=log.output_tokens,
        cost=log.cost,
        latency_ms=log.latency_ms,
        ttft_ms=log.ttft_ms,
        cancelled=log.cancelled,
        usage_estimated=log.usage_estimated,
        attempts_count=row.attempts_count,
    )


async def list_requests(
    session: AsyncSession,
    filters: UsageFilters,
    status: RequestStatus | None,
    limit: int,
    offset: int,
) -> tuple[list[RequestItem], int]:
    """One page of matching requests, newest first, and the total number of matches."""
    count = _apply_status(apply_filters(select(func.count(RequestLog.id)), filters), status)
    total: int = (await session.execute(count)).scalar_one()
    stmt = _apply_status(apply_filters(_request_rows(), filters), status)
    # The id tie-breaker keeps pages stable when timestamps are equal.
    stmt = stmt.order_by(RequestLog.created_at.desc(), RequestLog.id.desc())
    rows = (await session.execute(stmt.limit(limit).offset(offset))).all()
    return [_request_item(row) for row in rows], total


def _attempt_item(attempt: RequestAttempt) -> AttemptItem:
    return AttemptItem(
        attempt_no=attempt.attempt_no,
        deployment=attempt.deployment,
        provider=attempt.provider,
        model_id=attempt.model_id,
        status_code=attempt.status_code,
        error=attempt.error,
        latency_ms=attempt.latency_ms,
        created_at=attempt.created_at,
    )


async def get_request(session: AsyncSession, request_id: UUID) -> RequestDetail | None:
    """One request with its attempts in order, or None if it does not exist."""
    stmt = _request_rows().where(RequestLog.id == request_id)
    row = (await session.execute(stmt)).one_or_none()
    if row is None:
        return None
    attempts = (
        select(RequestAttempt)
        .where(RequestAttempt.request_id == request_id)
        .order_by(RequestAttempt.attempt_no)
    )
    found = (await session.execute(attempts)).scalars().all()
    # dict() keeps the raw values; model_dump() would turn cost into a string.
    return RequestDetail(**dict(_request_item(row)), attempts=[_attempt_item(a) for a in found])


def _is_failed_attempt() -> ColumnElement[bool]:
    """A successful attempt is stored with neither a status code nor an error."""
    return or_(RequestAttempt.status_code.is_not(None), RequestAttempt.error.is_not(None))


def _is_injected_attempt() -> ColumnElement[bool]:
    # coalesce: NOT of a NULL comparison is NULL, which would drop successful attempts.
    error = func.coalesce(RequestAttempt.error, "")
    return or_(*(error.startswith(prefix) for prefix in INJECTED_ERROR_PREFIXES))


async def _attempt_stats(
    session: AsyncSession,
    filters: UsageFilters,
    key: ColumnElement[str],
    include_injected: bool,
) -> list[ProviderStat]:
    """Attempt statistics per `key`, highest error rate first."""
    attempts = func.count(RequestAttempt.id)
    failures = func.sum(case((_is_failed_attempt(), 1), else_=0))
    stmt = select(
        key.label("key"),
        attempts.label("attempts"),
        failures.label("failures"),
        func.round(func.avg(RequestAttempt.latency_ms)).label("avg_latency_ms"),
    ).join_from(RequestAttempt, RequestLog, RequestAttempt.request_id == RequestLog.id)
    stmt = apply_filters(stmt, filters)
    if not include_injected:
        stmt = stmt.where(not_(_is_injected_attempt()))
    # Grouped by output name for the same reason as the day series: `key` may bind params.
    stmt = stmt.group_by("key").order_by((failures / attempts).desc(), attempts.desc(), "key")
    rows = (await session.execute(stmt)).all()
    return [
        ProviderStat(
            key=row.key,
            attempts=row.attempts,
            failures=row.failures,
            error_rate=row.failures / row.attempts,
            avg_latency_ms=int(row.avg_latency_ms),
        )
        for row in rows
    ]


async def get_provider_stats(
    session: AsyncSession, filters: UsageFilters, include_injected: bool
) -> ProviderStats:
    """Upstream attempt statistics by vendor and by deployment for matching requests."""
    vendor = func.split_part(RequestAttempt.model_id, "/", 1)
    deployment = RequestAttempt.deployment.expression
    return ProviderStats(
        by_vendor=await _attempt_stats(session, filters, vendor, include_injected),
        by_deployment=await _attempt_stats(session, filters, deployment, include_injected),
    )
