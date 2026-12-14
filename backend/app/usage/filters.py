"""Query filters shared by the usage and request log endpoints."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import Query

from app.api.errors import invalid_request
from app.schemas.common import CONTROL_CHARACTERS_MESSAGE, has_control_characters

DEFAULT_RANGE_DAYS = 7
MAX_RANGE_DAYS = 366
# Margins inside date.min/max so day arithmetic and UTC conversion cannot overflow.
MIN_DATE = date.min + timedelta(days=DEFAULT_RANGE_DAYS)
MAX_DATE = date.max - timedelta(days=1)


@dataclass(frozen=True)
class UsageFilters:
    """Validated filters. `date_from` and `date_to` are inclusive local dates in `tz`."""

    date_from: date
    date_to: date
    tz: str
    api_key_id: UUID | None
    model: str | None


def _load_zone(tz: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz)
    # ValueError: malformed key; OSError: key naming a directory or too long for a path.
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise invalid_request(f"Unknown time zone: {tz!r}.", param="tz") from exc


def _check_bounds(value: date | None, param: str) -> None:
    if value is not None and not MIN_DATE <= value <= MAX_DATE:
        raise invalid_request(f"'{param}' must be between {MIN_DATE} and {MAX_DATE}.", param=param)


def _check_text(value: str | None, param: str) -> None:
    """Checked by hand so the error's `param` is the name, not "query.<name>"."""
    if value is not None and has_control_characters(value):
        raise invalid_request(f"{param}: {CONTROL_CHARACTERS_MESSAGE}", param=param)


def _check_range(date_from: date, date_to: date) -> None:
    if date_from > date_to:
        raise invalid_request("'from' must not be after 'to'.", param="from")
    if (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        raise invalid_request(
            f"The date range must not exceed {MAX_RANGE_DAYS} days.", param="from"
        )


def usage_filters(
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    tz: str = "UTC",
    api_key_id: UUID | None = None,
    model: str | None = None,
) -> UsageFilters:
    """Parse and validate usage filters; the default range is the last 7 days in `tz`."""
    zone = _load_zone(tz)
    _check_text(model, "model")
    _check_bounds(from_, "from")
    _check_bounds(to, "to")
    date_to = to if to is not None else datetime.now(zone).date()
    date_from = from_ if from_ is not None else date_to - timedelta(days=DEFAULT_RANGE_DAYS - 1)
    _check_range(date_from, date_to)
    return UsageFilters(date_from, date_to, tz, api_key_id, model)


def _local_midnight_utc(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time.min, tzinfo=zone).astimezone(UTC)


def utc_bounds(filters: UsageFilters) -> tuple[datetime, datetime]:
    """Return ``(start_utc, end_utc_exclusive)`` covering the filters' local dates."""
    zone = ZoneInfo(filters.tz)
    return (
        _local_midnight_utc(filters.date_from, zone),
        _local_midnight_utc(filters.date_to + timedelta(days=1), zone),
    )
