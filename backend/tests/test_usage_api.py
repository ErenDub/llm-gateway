"""GET /admin/usage: auth, totals, series, filters and validation."""

import uuid
from datetime import UTC, datetime, tzinfo
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey
from tests.helpers import CreateApiKey
from tests.usage_factory import add_request

URL = "/admin/usage"
MARCH = {"from": "2026-03-10", "to": "2026-03-14"}
FROZEN_NOW = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)


def _march(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 3, day, hour, tzinfo=UTC)


async def _get_usage(
    client: AsyncClient, headers: dict[str, str], params: dict[str, str]
) -> dict[str, Any]:
    response = await client.get(URL, params=params, headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _seed_two_keys(
    db_session: AsyncSession, create_api_key: CreateApiKey
) -> tuple[ApiKey, ApiKey]:
    """`alice` costs 0.003 over two cheap-model requests, `bob` 0.005 over one."""
    alice, _ = await create_api_key("alice")
    bob, _ = await create_api_key("bob")
    for key, alias, cost, tokens in [
        (alice, "cheap", "0.001", 10),
        (alice, "cheap", "0.002", 20),
        (bob, "pricey", "0.005", 50),
    ]:
        await add_request(
            db_session,
            api_key=key,
            alias=alias,
            created_at=_march(11),
            input_tokens=tokens,
            output_tokens=tokens // 2,
            cost=cost,
        )
    return alice, bob


async def test_usage_requires_admin_token(client: AsyncClient) -> None:
    response = await client.get(URL)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_api_key"


async def test_totals_count_http_errors_and_interrupted_streams(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    key, _ = await create_api_key()
    rows: list[tuple[int, str | None, int, int, str]] = [
        (200, None, 100, 40, "0.001"),
        (200, None, 200, 60, "0.002"),
        (502, "server_error", 0, 0, "0"),
        (200, "stream_interrupted", 50, 5, "0.0005"),
    ]
    for status_code, error_type, input_tokens, output_tokens, cost in rows:
        await add_request(
            db_session,
            api_key=key,
            alias="fast",
            created_at=_march(11),
            status_code=status_code,
            error_type=error_type,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
        )

    body = await _get_usage(client, admin_headers, MARCH)

    assert body["totals"] == {
        "requests": 4,
        "errors": 2,
        "error_rate": 0.5,
        "input_tokens": 350,
        "output_tokens": 105,
        "cost": "0.00350000",
    }


async def test_cancelled_requests_are_not_errors(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    key, _ = await create_api_key()
    for cancelled in (False, True):
        await add_request(
            db_session,
            api_key=key,
            alias="fast",
            created_at=_march(11),
            input_tokens=10,
            output_tokens=3,
            stream=True,
            cancelled=cancelled,
        )

    body = await _get_usage(client, admin_headers, MARCH)

    assert body["totals"]["requests"] == 2
    assert (body["totals"]["errors"], body["totals"]["error_rate"]) == (0, 0.0)


async def test_default_range_is_the_last_seven_days(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "FrozenDatetime":
            return cls.fromtimestamp(FROZEN_NOW.timestamp(), tz)

    monkeypatch.setattr("app.usage.filters.datetime", FrozenDatetime)
    key, _ = await create_api_key()
    for created_at, tokens in [
        (datetime(2026, 6, 8, 23, 59, 59, tzinfo=UTC), 1),  # just before the range
        (datetime(2026, 6, 9, 0, 0, tzinfo=UTC), 10),  # first instant of the range
        (datetime(2026, 6, 15, 23, 59, 59, tzinfo=UTC), 100),  # last second of today
        (datetime(2026, 6, 16, 0, 0, tzinfo=UTC), 1000),  # tomorrow
    ]:
        await add_request(
            db_session, api_key=key, alias="fast", created_at=created_at, input_tokens=tokens
        )

    body = await _get_usage(client, admin_headers, {})

    assert (body["from"], body["to"]) == ("2026-06-09", "2026-06-15")
    assert body["totals"]["requests"] == 2
    assert body["totals"]["input_tokens"] == 110
    assert len(body["series"]) == 7


async def test_day_series_fills_empty_days_in_date_order(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    key, _ = await create_api_key()
    # Inserted newest first, so the order cannot come from insertion.
    for day, cost in [(13, "0.002"), (11, "0.001")]:
        await add_request(db_session, api_key=key, alias="fast", created_at=_march(day), cost=cost)

    body = await _get_usage(client, admin_headers, {**MARCH, "group_by": "day"})

    series = body["series"]
    assert [b["bucket"] for b in series] == [f"2026-03-{day}" for day in range(10, 15)]
    assert [b["requests"] for b in series] == [0, 1, 0, 1, 0]
    assert [b["cost"] for b in series] == [
        "0.00000000",
        "0.00100000",
        "0.00000000",
        "0.00200000",
        "0.00000000",
    ]
    assert series[0] == {
        "bucket": "2026-03-10",
        "label": "2026-03-10",
        "requests": 0,
        "errors": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost": "0.00000000",
    }


@pytest.mark.parametrize(
    ("tz", "expected_day"), [("UTC", "2026-12-10"), ("Asia/Tbilisi", "2026-12-11")]
)
async def test_day_buckets_follow_the_time_zone(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
    tz: str,
    expected_day: str,
) -> None:
    key, _ = await create_api_key()
    created_at = datetime(2026, 12, 10, 22, 30, tzinfo=UTC)
    await add_request(db_session, api_key=key, alias="fast", created_at=created_at)

    params = {"from": "2026-12-10", "to": "2026-12-11", "tz": tz}
    body = await _get_usage(client, admin_headers, params)

    assert [b["bucket"] for b in body["series"] if b["requests"]] == [expected_day]


async def test_model_series_is_ordered_by_cost(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    await _seed_two_keys(db_session, create_api_key)

    body = await _get_usage(client, admin_headers, {**MARCH, "group_by": "model"})

    assert [(b["bucket"], b["label"], b["requests"], b["cost"]) for b in body["series"]] == [
        ("pricey", "pricey", 1, "0.00500000"),
        ("cheap", "cheap", 2, "0.00300000"),
    ]


async def test_key_series_is_labelled_and_ordered_by_cost(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    alice, bob = await _seed_two_keys(db_session, create_api_key)

    body = await _get_usage(client, admin_headers, {**MARCH, "group_by": "key"})

    assert [(b["bucket"], b["label"], b["cost"]) for b in body["series"]] == [
        (str(bob.id), f"bob · {bob.key_prefix}", "0.00500000"),
        (str(alice.id), f"alice · {alice.key_prefix}", "0.00300000"),
    ]


async def test_api_key_and_model_filters_narrow_totals(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    alice, _ = await _seed_two_keys(db_session, create_api_key)

    by_key = await _get_usage(client, admin_headers, {**MARCH, "api_key_id": str(alice.id)})
    by_model = await _get_usage(client, admin_headers, {**MARCH, "model": "pricey"})
    both = await _get_usage(
        client, admin_headers, {**MARCH, "api_key_id": str(alice.id), "model": "pricey"}
    )

    assert (by_key["totals"]["requests"], by_key["totals"]["cost"]) == (2, "0.00300000")
    assert (by_model["totals"]["requests"], by_model["totals"]["cost"]) == (1, "0.00500000")
    assert both["totals"]["requests"] == 0


@pytest.mark.parametrize(
    "extra", [{"model": "no-such-model"}, {"api_key_id": str(uuid.UUID(int=0))}]
)
async def test_unmatched_filter_returns_zeros(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
    extra: dict[str, str],
) -> None:
    await _seed_two_keys(db_session, create_api_key)

    body = await _get_usage(client, admin_headers, {**MARCH, **extra})

    assert body["totals"] == {
        "requests": 0,
        "errors": 0,
        "error_rate": 0.0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cost": "0.00000000",
    }


@pytest.mark.parametrize(
    ("params", "param"),
    [
        ({"from": "2026-03-11", "to": "2026-03-10"}, "from"),
        ({"from": "2025-01-01", "to": "2026-01-02"}, "from"),  # 367 days, both ends included
        ({"tz": "Mars/Base"}, "tz"),
        ({"group_by": "week"}, "group_by"),
    ],
)
async def test_invalid_query_is_an_openai_400(
    client: AsyncClient,
    admin_headers: dict[str, str],
    params: dict[str, str],
    param: str,
) -> None:
    response = await client.get(URL, params=params, headers=admin_headers)

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["type"] == "invalid_request_error"
    assert error["param"] == param
    assert error["message"]
