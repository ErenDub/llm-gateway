"""Admin endpoints for usage reporting and the request log."""

from typing import Annotated, get_args
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.api.errors import invalid_request, not_found
from app.db.session import get_session
from app.schemas.usage import ProviderStats, RequestDetail, RequestList, UsageResponse
from app.usage.filters import UsageFilters, usage_filters
from app.usage.queries import (
    GroupBy,
    RequestStatus,
    get_provider_stats,
    get_request,
    get_series,
    get_totals,
    list_requests,
)

REQUEST_NOT_FOUND_MESSAGE = "Request not found"
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200
MAX_OFFSET = 2**63 - 1  # Postgres OFFSET is a bigint; larger values would be a 500.
GROUPINGS: dict[str, GroupBy] = {value: value for value in get_args(GroupBy)}

router = APIRouter(prefix="/admin", tags=["admin: usage"], dependencies=[Depends(require_admin)])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
FiltersDep = Annotated[UsageFilters, Depends(usage_filters)]


def parse_group_by(group_by: str = "day") -> GroupBy:
    """Validate by hand so the error's `param` is "group_by", not "query.group_by"."""
    if group_by not in GROUPINGS:
        allowed = ", ".join(GROUPINGS)
        raise invalid_request(f"'group_by' must be one of: {allowed}.", param="group_by")
    return GROUPINGS[group_by]


@router.get("/usage", response_model=UsageResponse)
async def get_usage(
    filters: FiltersDep,
    group_by: Annotated[GroupBy, Depends(parse_group_by)],
    session: SessionDep,
) -> UsageResponse:
    """Totals and a series for the filtered requests."""
    return UsageResponse(
        from_=filters.date_from,
        to=filters.date_to,
        tz=filters.tz,
        group_by=group_by,
        totals=await get_totals(session, filters),
        series=await get_series(session, filters, group_by),
    )


@router.get("/usage/providers", response_model=ProviderStats)
async def get_usage_providers(
    filters: FiltersDep, session: SessionDep, include_injected: bool = True
) -> ProviderStats:
    """Upstream attempt statistics, optionally without injected faults."""
    return await get_provider_stats(session, filters, include_injected)


@router.get("/requests", response_model=RequestList)
async def get_requests(
    filters: FiltersDep,
    session: SessionDep,
    status: RequestStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> RequestList:
    """A page of the filtered requests, newest first."""
    items, total = await list_requests(session, filters, status, limit, offset)
    return RequestList(data=items, total=total, limit=limit, offset=offset)


@router.get("/requests/{request_id}", response_model=RequestDetail)
async def get_request_detail(request_id: UUID, session: SessionDep) -> RequestDetail:
    """One request and its upstream attempts."""
    detail = await get_request(session, request_id)
    if detail is None:
        raise not_found(REQUEST_NOT_FOUND_MESSAGE)
    return detail
