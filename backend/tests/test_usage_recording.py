"""Usage recording for POST /v1/chat/completions: requests and request_attempts rows."""

import logging
import uuid
from decimal import Decimal
from typing import Any

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import ApiKey
from app.db.models import RequestAttempt, RequestLog
from app.usage import recorder
from tests.helpers import CreateApiKey
from tests.upstream import mock_chat_upstream, ok_response

ENDPOINT = "/v1/chat/completions"
ALIAS = "test-chat"
PRIMARY = "vendor-a/model-1"
SECONDARY = "vendor-b/model-2"
TERTIARY = "vendor-c/model-3"
PROVIDER = "kodikrouter"


def _request(model: str = ALIAS) -> dict[str, Any]:
    return {"model": model, "messages": [{"role": "user", "content": "hi"}]}


def _upstream_error(status: int, message: str = "upstream failed") -> httpx.Response:
    body = {"error": {"message": message, "type": "invalid_request_error", "code": None}}
    return httpx.Response(status, json=body)


def _without_usage() -> httpx.Response:
    body = ok_response().json()
    del body["usage"]
    return httpx.Response(200, json=body)


@pytest_asyncio.fixture
async def api_key(create_api_key: CreateApiKey) -> tuple[ApiKey, dict[str, str]]:
    key, plain_key = await create_api_key()
    return key, {"Authorization": f"Bearer {plain_key}"}


async def _post(
    client: AsyncClient, headers: dict[str, str], body: dict[str, Any] | None = None
) -> httpx.Response:
    return await client.post(ENDPOINT, json=body or _request(), headers=headers)


async def _only_request(db_session: AsyncSession, resp: httpx.Response) -> RequestLog:
    rows = (await db_session.scalars(select(RequestLog))).all()
    assert len(rows) == 1
    row = rows[0]
    assert row.id == uuid.UUID(resp.headers["X-Request-Id"])
    return row


async def _attempts(db_session: AsyncSession, request_id: uuid.UUID) -> list[RequestAttempt]:
    stmt = (
        select(RequestAttempt)
        .where(RequestAttempt.request_id == request_id)
        .order_by(RequestAttempt.attempt_no)
    )
    return list((await db_session.scalars(stmt)).all())


async def _count(db_session: AsyncSession, model: type[RequestLog | RequestAttempt]) -> int:
    count = await db_session.scalar(select(func.count()).select_from(model))
    assert count is not None
    return count


async def _assert_no_rows(db_session: AsyncSession) -> None:
    assert await _count(db_session, RequestLog) == 0
    assert await _count(db_session, RequestAttempt) == 0


def _assert_ok_attempt(attempt: RequestAttempt, attempt_no: int, deployment: str) -> None:
    assert attempt.attempt_no == attempt_no
    assert attempt.deployment == deployment
    assert attempt.provider == PROVIDER
    assert attempt.model_id
    assert attempt.status_code is None
    assert attempt.error is None
    assert attempt.latency_ms >= 0


def _assert_failed_attempt(attempt: RequestAttempt, attempt_no: int, status: int) -> None:
    assert attempt.attempt_no == attempt_no
    assert attempt.status_code == status
    assert attempt.error


def _assert_failed_request(row: RequestLog, status: int) -> None:
    assert row.status_code == status
    assert row.error_type
    assert row.error_message
    assert row.final_deployment is None
    assert row.provider is None
    assert row.cost == Decimal("0")


# --- success ---------------------------------------------------------------------


async def test_success_on_primary_records_request_and_attempt(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
) -> None:
    key, headers = api_key
    mock_chat_upstream(
        respx_mock, {PRIMARY: ok_response(prompt_tokens=1000, completion_tokens=500)}
    )

    resp = await _post(client, headers)

    assert resp.status_code == 200
    row = await _only_request(db_session, resp)
    assert row.api_key_id == key.id
    assert row.alias == ALIAS
    assert row.stream is False
    assert row.status_code == 200
    assert row.final_deployment == "test-chat.primary"
    assert row.provider == PROVIDER
    assert (row.input_tokens, row.output_tokens) == (1000, 500)
    assert row.cost == Decimal("0.00200000")
    assert isinstance(row.latency_ms, int) and row.latency_ms >= 0
    assert row.error_type is None and row.error_message is None
    attempts = await _attempts(db_session, row.id)
    assert len(attempts) == 1
    _assert_ok_attempt(attempts[0], 1, "test-chat.primary")
    assert attempts[0].model_id == PRIMARY


async def test_fallback_is_priced_with_serving_deployment(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
) -> None:
    _, headers = api_key
    mock_chat_upstream(
        respx_mock,
        {
            PRIMARY: _upstream_error(503),
            SECONDARY: ok_response(prompt_tokens=1000, completion_tokens=500),
        },
    )

    resp = await _post(client, headers)

    assert resp.status_code == 200
    row = await _only_request(db_session, resp)
    assert row.status_code == 200
    assert row.final_deployment == "test-chat.secondary"
    assert row.cost == Decimal("0.00125000")
    attempts = await _attempts(db_session, row.id)
    assert [a.attempt_no for a in attempts] == [1, 2]
    _assert_failed_attempt(attempts[0], 1, 503)
    assert attempts[0].deployment == "test-chat.primary"
    _assert_ok_attempt(attempts[1], 2, "test-chat.secondary")
    assert attempts[1].model_id == SECONDARY


async def test_response_without_usage_records_zero_tokens_and_cost(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
) -> None:
    _, headers = api_key
    mock_chat_upstream(respx_mock, {PRIMARY: _without_usage()})

    resp = await _post(client, headers)

    assert resp.status_code == 200
    row = await _only_request(db_session, resp)
    assert row.status_code == 200
    assert (row.input_tokens, row.output_tokens) == (0, 0)
    assert row.cost == Decimal("0")


# --- failures --------------------------------------------------------------------


async def test_non_retryable_400_is_recorded_without_deployment(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
) -> None:
    _, headers = api_key
    mock_chat_upstream(respx_mock, {PRIMARY: _upstream_error(400, "bad request")})

    resp = await _post(client, headers)

    assert resp.status_code == 400
    row = await _only_request(db_session, resp)
    _assert_failed_request(row, 400)
    attempts = await _attempts(db_session, row.id)
    assert len(attempts) == 1
    _assert_failed_attempt(attempts[0], 1, 400)


async def test_upstream_401_is_recorded_as_502_upstream_auth_error(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
) -> None:
    _, headers = api_key
    mock_chat_upstream(respx_mock, {PRIMARY: _upstream_error(401)})

    resp = await _post(client, headers)

    assert resp.status_code == 502
    row = await _only_request(db_session, resp)
    _assert_failed_request(row, 502)
    assert row.error_type == "upstream_auth_error"
    attempts = await _attempts(db_session, row.id)
    assert len(attempts) == 1
    _assert_failed_attempt(attempts[0], 1, 401)


async def test_all_deployments_failing_records_last_error_and_every_attempt(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
) -> None:
    _, headers = api_key
    mock_chat_upstream(
        respx_mock,
        {
            PRIMARY: _upstream_error(503),
            SECONDARY: _upstream_error(502),
            TERTIARY: _upstream_error(504),
        },
    )

    resp = await _post(client, headers)

    assert resp.status_code == 504
    row = await _only_request(db_session, resp)
    _assert_failed_request(row, 504)
    attempts = await _attempts(db_session, row.id)
    assert len(attempts) == 3
    for attempt_no, (attempt, status) in enumerate(
        zip(attempts, (503, 502, 504), strict=True), start=1
    ):
        _assert_failed_attempt(attempt, attempt_no, status)


async def test_unknown_alias_is_recorded_as_404_without_attempts(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
) -> None:
    _, headers = api_key
    upstream = mock_chat_upstream(respx_mock, {})

    resp = await _post(client, headers, _request("nope"))

    assert resp.status_code == 404
    assert upstream.payloads == []
    row = await _only_request(db_session, resp)
    _assert_failed_request(row, 404)
    assert row.alias == "nope"
    assert row.error_type == "model_not_found"
    assert await _attempts(db_session, row.id) == []


# --- nothing recorded ------------------------------------------------------------


async def test_invalid_body_writes_no_rows(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
) -> None:
    _, headers = api_key

    resp = await _post(client, headers, {"model": ALIAS, "messages": []})

    assert resp.status_code == 400
    await _assert_no_rows(db_session)


async def test_missing_key_writes_no_rows(client: AsyncClient, db_session: AsyncSession) -> None:
    resp = await client.post(ENDPOINT, json=_request())

    assert resp.status_code == 401
    await _assert_no_rows(db_session)


# --- fail-open -------------------------------------------------------------------


async def test_recording_failure_is_logged_and_does_not_affect_the_response(
    client: AsyncClient,
    db_session: AsyncSession,
    api_key: tuple[ApiKey, dict[str, str]],
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, headers = api_key
    mock_chat_upstream(respx_mock, {PRIMARY: ok_response()})

    async def _boom(*_: object) -> None:
        raise RuntimeError("database is down")

    monkeypatch.setattr(recorder, "record_usage", _boom)

    with caplog.at_level(logging.ERROR, logger=recorder.__name__):
        resp = await _post(client, headers)

    assert resp.status_code == 200
    assert resp.headers["X-Gateway-Deployment"] == "test-chat.primary"
    await _assert_no_rows(db_session)
    request_id = resp.headers["X-Request-Id"]
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert any(request_id in r.getMessage() for r in errors)
