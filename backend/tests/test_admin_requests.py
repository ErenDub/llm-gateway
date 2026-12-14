"""Admin request log, request detail and provider statistics endpoints."""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ApiKey
from tests.helpers import CreateApiKey, assert_openai_error
from tests.upstream import mock_chat_upstream, ok_response
from tests.usage_factory import SeedAttempt, add_request

REQUESTS_URL = "/admin/requests"
PROVIDERS_URL = "/admin/usage/providers"
RANGE = {"from": "2026-03-10", "to": "2026-03-14"}


def _march(day: int) -> datetime:
    return datetime(2026, 3, day, 12, tzinfo=UTC)


async def _get(
    client: AsyncClient,
    headers: dict[str, str],
    url: str,
    params: dict[str, str] | None = None,
) -> dict[str, Any]:
    response = await client.get(url, params=params, headers=headers)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def _seed_log(
    db_session: AsyncSession, create_api_key: CreateApiKey
) -> tuple[ApiKey, ApiKey]:
    """Five requests, m1 (oldest) to m5 (newest); m2 and m4 are errors."""
    alice, _ = await create_api_key("alice")
    bob, _ = await create_api_key("bob")
    rows: list[tuple[ApiKey, str, int, str | None, int]] = [
        (alice, "m1", 200, None, 1),
        (alice, "m2", 502, "server_error", 3),
        (bob, "m3", 200, None, 0),
        (bob, "m4", 200, "stream_interrupted", 1),
        (alice, "m5", 200, None, 2),
    ]
    # Inserted out of date order, so "newest first" cannot come from insertion order.
    for index in (2, 4, 0, 3, 1):
        key, alias, status_code, error_type, attempts = rows[index]
        await add_request(
            db_session,
            api_key=key,
            alias=alias,
            created_at=_march(10 + index),
            status_code=status_code,
            error_type=error_type,
            cost="0.0015",
            attempts=[SeedAttempt()] * attempts,
        )
    return alice, bob


def _aliases(body: dict[str, Any]) -> list[str]:
    return [item["alias"] for item in body["data"]]


async def test_requests_are_listed_newest_first_with_key_cost_and_attempts(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    alice, bob = await _seed_log(db_session, create_api_key)

    body = await _get(client, admin_headers, REQUESTS_URL, RANGE)

    assert (body["total"], body["limit"], body["offset"]) == (5, 50, 0)
    assert _aliases(body) == ["m5", "m4", "m3", "m2", "m1"]
    assert [item["attempts_count"] for item in body["data"]] == [2, 1, 0, 3, 1]
    assert {item["cost"] for item in body["data"]} == {"0.00150000"}
    for item, key in zip(body["data"], [alice, bob, bob, alice, alice], strict=True):
        assert item["api_key"] == {"id": str(key.id), "name": key.name, "prefix": key.key_prefix}


@pytest.mark.parametrize(
    ("limit", "offset", "aliases"),
    [(2, 0, ["m5", "m4"]), (2, 2, ["m3", "m2"]), (2, 4, ["m1"]), (2, 10, [])],
)
async def test_requests_paging_keeps_the_full_total(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
    limit: int,
    offset: int,
    aliases: list[str],
) -> None:
    await _seed_log(db_session, create_api_key)
    params = {**RANGE, "limit": str(limit), "offset": str(offset)}

    body = await _get(client, admin_headers, REQUESTS_URL, params)

    assert (body["total"], body["limit"], body["offset"]) == (5, limit, offset)
    assert _aliases(body) == aliases


@pytest.mark.parametrize(
    ("status", "aliases"), [("error", ["m4", "m2"]), ("ok", ["m5", "m3", "m1"])]
)
async def test_requests_status_filter(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
    status: str,
    aliases: list[str],
) -> None:
    await _seed_log(db_session, create_api_key)

    body = await _get(client, admin_headers, REQUESTS_URL, {**RANGE, "status": status})

    assert body["total"] == len(aliases)
    assert _aliases(body) == aliases


async def test_requests_filter_by_key_and_model(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    _, bob = await _seed_log(db_session, create_api_key)

    by_key = await _get(client, admin_headers, REQUESTS_URL, {**RANGE, "api_key_id": str(bob.id)})
    by_model = await _get(client, admin_headers, REQUESTS_URL, {**RANGE, "model": "m2"})

    assert (by_key["total"], _aliases(by_key)) == (2, ["m4", "m3"])
    assert (by_model["total"], _aliases(by_model)) == (1, ["m2"])


async def test_request_detail_orders_attempts_by_attempt_no(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    key, _ = await create_api_key("alice")
    request = await add_request(
        db_session,
        api_key=key,
        alias="m1",
        created_at=_march(11),
        cost="0.0015",
        attempts=[
            SeedAttempt(attempt_no=3, deployment="third"),
            SeedAttempt(attempt_no=1, deployment="first", status_code=503, error="http: down"),
            SeedAttempt(attempt_no=2, deployment="second", status_code=None, error="timeout: slow"),
        ],
    )

    body = await _get(client, admin_headers, f"{REQUESTS_URL}/{request.id}")

    assert body["id"] == str(request.id)
    assert body["api_key"]["prefix"] == key.key_prefix
    assert (body["cost"], body["attempts_count"]) == ("0.00150000", 3)
    assert [(a["attempt_no"], a["deployment"]) for a in body["attempts"]] == [
        (1, "first"),
        (2, "second"),
        (3, "third"),
    ]


@pytest.mark.parametrize(("request_id", "status"), [(str(uuid.UUID(int=0)), 404), ("abc", 400)])
async def test_request_detail_errors(
    client: AsyncClient, admin_headers: dict[str, str], request_id: str, status: int
) -> None:
    response = await client.get(f"{REQUESTS_URL}/{request_id}", headers=admin_headers)

    assert_openai_error(response, status, "invalid_request_error")


async def _seed_attempts(db_session: AsyncSession, create_api_key: CreateApiKey) -> None:
    """vendor-a fails 2 of 3 attempts (one injected), vendor-b 0 of 2."""
    key, _ = await create_api_key()

    def a(
        deployment: str, ms: int, status: int | None = None, error: str | None = None
    ) -> SeedAttempt:
        return SeedAttempt(deployment, "p", "vendor-a/model", status, error, ms)

    def b(ms: int) -> SeedAttempt:
        return SeedAttempt("b1", "p", "vendor-b/model", latency_ms=ms)

    # Errors are stored as "<kind>: <message>", so an injected one starts with its kind.
    for attempts in (
        [a("a1", 10, 503, "http: injected: status 503"), b(20)],
        [a("a2", 50, error="timeout: timed out"), b(40)],
        [a("a1", 30, 200)],
    ):
        await add_request(
            db_session, api_key=key, alias="m", created_at=_march(11), attempts=attempts
        )


def _stats(items: list[dict[str, Any]]) -> list[tuple[str, int, int, float, int]]:
    fields = ("key", "attempts", "failures", "error_rate", "avg_latency_ms")
    return [tuple(item[field] for field in fields) for item in items]  # type: ignore[misc]


async def test_provider_stats_by_vendor_and_deployment(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    await _seed_attempts(db_session, create_api_key)

    body = await _get(client, admin_headers, PROVIDERS_URL, RANGE)

    assert _stats(body["by_vendor"]) == [
        ("vendor-a", 3, 2, 0.6667, 30),
        ("vendor-b", 2, 0, 0.0, 30),
    ]
    assert _stats(body["by_deployment"]) == [
        ("a2", 1, 1, 1.0, 50),
        ("a1", 2, 1, 0.5, 20),
        ("b1", 2, 0, 0.0, 30),
    ]


async def test_provider_stats_can_exclude_injected_failures(
    client: AsyncClient,
    admin_headers: dict[str, str],
    db_session: AsyncSession,
    create_api_key: CreateApiKey,
) -> None:
    await _seed_attempts(db_session, create_api_key)

    params = {**RANGE, "include_injected": "false"}
    body = await _get(client, admin_headers, PROVIDERS_URL, params)

    assert _stats(body["by_vendor"]) == [
        ("vendor-a", 2, 1, 0.5, 40),
        ("vendor-b", 2, 0, 0.0, 30),
    ]
    # Equal error rates are ordered by attempts, most first.
    assert _stats(body["by_deployment"]) == [
        ("a2", 1, 1, 1.0, 50),
        ("b1", 2, 0, 0.0, 30),
        ("a1", 1, 0, 0.0, 30),
    ]


async def test_gateway_requests_show_up_in_usage_and_request_log(
    client: AsyncClient,
    admin_headers: dict[str, str],
    create_api_key: CreateApiKey,
    respx_mock: respx.MockRouter,
) -> None:
    key, plain_key = await create_api_key("e2e")
    mock_chat_upstream(
        respx_mock,
        {
            "vendor-a/model-1": httpx.Response(503),
            "vendor-b/model-2": ok_response(prompt_tokens=10, completion_tokens=5),
            "vendor-a/model-4": ok_response(prompt_tokens=100, completion_tokens=50),
        },
    )
    for alias in ("test-chat", "test-single"):
        response = await client.post(
            "/v1/chat/completions",
            json={"model": alias, "messages": [{"role": "user", "content": "hi"}]},
            headers={"Authorization": f"Bearer {plain_key}"},
        )
        assert response.status_code == 200, response.text

    # No dates: rows written by the gateway fall in the default range.
    usage = await _get(client, admin_headers, "/admin/usage")
    log = await _get(client, admin_headers, REQUESTS_URL)

    assert usage["totals"] == {
        "requests": 2,
        "errors": 0,
        "error_rate": 0.0,
        "input_tokens": 110,
        "output_tokens": 55,
        "cost": "0.00106250",
    }
    assert log["total"] == 2
    items = {item["alias"]: item for item in log["data"]}
    fallback, single = items["test-chat"], items["test-single"]
    assert (fallback["attempts_count"], single["attempts_count"]) == (2, 1)
    assert fallback["final_deployment"] == "test-chat.secondary"
    assert (fallback["cost"], single["cost"]) == ("0.00001250", "0.00105000")
    assert fallback["api_key"]["id"] == str(key.id)
