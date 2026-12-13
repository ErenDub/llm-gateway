"""Response models for the usage, request log and provider statistics endpoints."""

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, PlainSerializer, Strict

from app.billing.pricing import COST_QUANTUM


def _format_cost(value: Decimal) -> str:
    # "f" keeps plain notation: str() would render a zero cost as "0E-8".
    return f"{value.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP):f}"


def _round_rate(value: float) -> float:
    return round(value, 4)


# Strict: only a Decimal is accepted, so a float can never enter a cost.
Cost = Annotated[Decimal, Strict(), PlainSerializer(_format_cost, return_type=str)]
ErrorRate = Annotated[float, AfterValidator(_round_rate)]


class UsageTotals(BaseModel):
    requests: int
    errors: int
    error_rate: ErrorRate
    input_tokens: int
    output_tokens: int
    cost: Cost


class UsageBucket(BaseModel):
    bucket: str
    label: str
    requests: int
    errors: int
    input_tokens: int
    output_tokens: int
    cost: Cost


class UsageResponse(BaseModel):
    model_config = ConfigDict(serialize_by_alias=True)

    from_: date = Field(serialization_alias="from")
    to: date
    tz: str
    group_by: str
    totals: UsageTotals
    series: list[UsageBucket]


class RequestApiKey(BaseModel):
    """The API key that made a request. Never exposes the key hash."""

    id: UUID
    name: str
    prefix: str


class RequestItem(BaseModel):
    id: UUID
    created_at: datetime
    api_key: RequestApiKey
    alias: str
    final_deployment: str | None
    provider: str | None
    stream: bool
    status_code: int
    error_type: str | None
    error_message: str | None
    input_tokens: int
    output_tokens: int
    cost: Cost
    latency_ms: int
    ttft_ms: int | None
    cancelled: bool
    usage_estimated: bool
    attempts_count: int


class AttemptItem(BaseModel):
    attempt_no: int
    deployment: str
    provider: str
    model_id: str
    status_code: int | None
    error: str | None
    latency_ms: int
    created_at: datetime


class RequestDetail(RequestItem):
    attempts: list[AttemptItem]


class RequestList(BaseModel):
    data: list[RequestItem]
    total: int
    limit: int
    offset: int


class ProviderStat(BaseModel):
    """Attempt statistics for one vendor or one deployment, named by `key`."""

    key: str
    attempts: int
    failures: int
    error_rate: ErrorRate
    avg_latency_ms: int


class ProviderStats(BaseModel):
    by_vendor: list[ProviderStat]
    by_deployment: list[ProviderStat]
