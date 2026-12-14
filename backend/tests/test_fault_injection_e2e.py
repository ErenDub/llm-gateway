"""End-to-end fault injection through POST /v1/chat/completions (upstream mocked)."""

from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
import pytest_asyncio
import respx
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app import main
from app.config import Settings, get_settings
from app.db.session import get_session, get_session_factory
from app.routing import Fault, FaultInjector
from tests.fakes import make_stream
from tests.helpers import CreateApiKey, assert_openai_error, parse_sse
from tests.test_usage_recording import _attempts, _only_request
from tests.upstream import mock_chat_upstream, ok_response, sse_response

ENDPOINT = "/v1/chat/completions"
ALIAS = "test-chat"
PRIMARY = "vendor-a/model-1"
SECONDARY = "vendor-b/model-2"
PRIMARY_DEPLOYMENT = "test-chat.primary"
SECONDARY_DEPLOYMENT = "test-chat.secondary"
REQUEST: dict[str, Any] = {"model": ALIAS, "messages": [{"role": "user", "content": "hi"}]}
TEXTS = ["Hel", "lo"]


@pytest_asyncio.fixture
async def auth_headers(create_api_key: CreateApiKey) -> dict[str, str]:
    _, plain_key = await create_api_key()
    return {"Authorization": f"Bearer {plain_key}"}


@pytest.fixture
def faults(app: FastAPI) -> FaultInjector:
    """The app's injector; the app is rebuilt per test, so no fault outlives its test."""
    injector: FaultInjector = app.state.faults
    return injector


def _assert_served_by(resp: httpx.Response, deployment: str, attempts: int) -> None:
    assert resp.status_code == 200
    assert resp.headers["X-Gateway-Deployment"] == deployment
    assert resp.headers["X-Gateway-Attempts"] == str(attempts)


async def test_503_fault_falls_back_without_calling_primary(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    faults: FaultInjector,
    respx_mock: respx.MockRouter,
) -> None:
    faults.set(PRIMARY_DEPLOYMENT, Fault(status_code=503))
    upstream = mock_chat_upstream(respx_mock, {SECONDARY: ok_response()})

    resp = await client.post(ENDPOINT, json=REQUEST, headers=auth_headers)

    _assert_served_by(resp, SECONDARY_DEPLOYMENT, attempts=2)
    assert upstream.calls_for(PRIMARY) == 0
    row = await _only_request(db_session, resp)
    first, second = await _attempts(db_session, row.id)
    assert (first.deployment, first.status_code) == (PRIMARY_DEPLOYMENT, 503)
    # The recorder prefixes every attempt error with its kind.
    assert first.error == "http: injected: status 503"
    assert (second.deployment, second.error) == (SECONDARY_DEPLOYMENT, None)


async def test_400_fault_is_returned_without_fallback(
    client: AsyncClient,
    auth_headers: dict[str, str],
    faults: FaultInjector,
    respx_mock: respx.MockRouter,
) -> None:
    faults.set(PRIMARY_DEPLOYMENT, Fault(status_code=400))
    upstream = mock_chat_upstream(respx_mock, {})

    resp = await client.post(ENDPOINT, json=REQUEST, headers=auth_headers)

    error = assert_openai_error(resp, 400, "invalid_request_error")
    assert error["message"] == "injected: status 400"
    assert resp.headers["X-Gateway-Attempts"] == "1"
    assert upstream.payloads == []


async def test_timeout_fault_falls_back(
    client: AsyncClient,
    auth_headers: dict[str, str],
    faults: FaultInjector,
    respx_mock: respx.MockRouter,
) -> None:
    faults.set(PRIMARY_DEPLOYMENT, Fault(status_code=None, timeout=True))
    upstream = mock_chat_upstream(respx_mock, {SECONDARY: ok_response()})

    resp = await client.post(ENDPOINT, json=REQUEST, headers=auth_headers)

    _assert_served_by(resp, SECONDARY_DEPLOYMENT, attempts=2)
    assert upstream.calls_for(PRIMARY) == 0


async def test_503_fault_on_stream_is_served_by_secondary(
    client: AsyncClient,
    auth_headers: dict[str, str],
    faults: FaultInjector,
    respx_mock: respx.MockRouter,
) -> None:
    faults.set(PRIMARY_DEPLOYMENT, Fault(status_code=503))
    stream = sse_response(make_stream(TEXTS, usage=(11, 7)))
    upstream = mock_chat_upstream(respx_mock, {SECONDARY: stream})

    resp = await client.post(ENDPOINT, json={**REQUEST, "stream": True}, headers=auth_headers)

    _assert_served_by(resp, SECONDARY_DEPLOYMENT, attempts=2)
    assert resp.headers["content-type"].startswith("text/event-stream")
    chunks, done_seen, _ = parse_sse(resp.text)
    assert done_seen
    choices = [choice for chunk in chunks for choice in chunk["choices"]]
    assert "".join(c["delta"].get("content", "") for c in choices) == "".join(TEXTS)
    assert upstream.calls_for(PRIMARY) == 0


async def test_single_use_fault_only_affects_the_first_request(
    client: AsyncClient,
    auth_headers: dict[str, str],
    faults: FaultInjector,
    respx_mock: respx.MockRouter,
) -> None:
    faults.set(PRIMARY_DEPLOYMENT, Fault(status_code=503, times=1))
    mock_chat_upstream(respx_mock, {PRIMARY: ok_response(), SECONDARY: ok_response()})

    first = await client.post(ENDPOINT, json=REQUEST, headers=auth_headers)
    second = await client.post(ENDPOINT, json=REQUEST, headers=auth_headers)

    _assert_served_by(first, SECONDARY_DEPLOYMENT, attempts=2)
    _assert_served_by(second, PRIMARY_DEPLOYMENT, attempts=1)


@pytest.mark.parametrize(
    ("fault", "code", "message"),
    [
        pytest.param(
            Fault(status_code=503, after_chunks=2),
            "upstream_stream_error",
            "injected: mid-stream failure after 2 chunks",
            id="status",
        ),
        pytest.param(
            Fault(status_code=None, timeout=True, after_chunks=2),
            "upstream_timeout",
            "injected: timeout after 2 chunks",
            id="timeout",
        ),
    ],
)
async def test_mid_stream_fault_cuts_the_stream_without_fallback(
    client: AsyncClient,
    auth_headers: dict[str, str],
    db_session: AsyncSession,
    faults: FaultInjector,
    respx_mock: respx.MockRouter,
    fault: Fault,
    code: str,
    message: str,
) -> None:
    faults.set(PRIMARY_DEPLOYMENT, fault)
    stream = sse_response(make_stream(TEXTS, usage=(11, 7)))
    upstream = mock_chat_upstream(respx_mock, {PRIMARY: stream})

    resp = await client.post(ENDPOINT, json={**REQUEST, "stream": True}, headers=auth_headers)

    _assert_served_by(resp, PRIMARY_DEPLOYMENT, attempts=1)
    events, done_seen, after_done = parse_sse(resp.text)
    assert done_seen and not after_done
    *chunks, last = events
    assert [c["delta"]["content"] for chunk in chunks for c in chunk["choices"]] == TEXTS
    assert last["error"]["code"] == code
    assert last["error"]["message"] == f"The upstream failed mid-stream: {message}"
    assert upstream.calls_for(PRIMARY) == 1
    row = await _only_request(db_session, resp)
    assert (row.status_code, row.error_type) == (200, "stream_interrupted")
    assert row.error_message == f"{code}: {message}"
    [attempt] = await _attempts(db_session, row.id)
    assert (attempt.deployment, attempt.status_code) == (PRIMARY_DEPLOYMENT, 200)


async def test_non_streaming_request_ignores_a_mid_stream_fault(
    client: AsyncClient,
    auth_headers: dict[str, str],
    faults: FaultInjector,
    respx_mock: respx.MockRouter,
) -> None:
    fault = Fault(status_code=503, after_chunks=1, times=1)
    faults.set(PRIMARY_DEPLOYMENT, fault)
    mock_chat_upstream(respx_mock, {PRIMARY: ok_response()})

    resp = await client.post(ENDPOINT, json=REQUEST, headers=auth_headers)

    _assert_served_by(resp, PRIMARY_DEPLOYMENT, attempts=1)
    assert faults.list() == {PRIMARY_DEPLOYMENT: fault}


# --- FAULTS setting --------------------------------------------------------------


def _app_with_faults_env(monkeypatch: pytest.MonkeyPatch, base: Settings, raw: str) -> FastAPI:
    """An app whose lifespan reads FAULTS from the environment, with test settings."""
    monkeypatch.setenv("FAULTS", raw)
    settings = Settings(**base.model_dump(exclude={"faults"}))
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    # The lifespan disposes the global engine on shutdown; tests use their own.
    monkeypatch.setattr(main, "engine", Mock(dispose=AsyncMock()))
    app = main.create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return app


@pytest_asyncio.fixture
async def configured_client(
    monkeypatch: pytest.MonkeyPatch,
    test_settings: Settings,
    app: FastAPI,
) -> AsyncIterator[AsyncClient]:
    """Client for an app started by the real lifespan with a fault in FAULTS."""
    raw = f'{{"{PRIMARY_DEPLOYMENT}": {{"status_code": 503}}}}'
    configured = _app_with_faults_env(monkeypatch, test_settings, raw)
    # Reuse the transactional DB overrides of the standard test app.
    for dependency in (get_session, get_session_factory):
        configured.dependency_overrides[dependency] = app.dependency_overrides[dependency]
    async with configured.router.lifespan_context(configured):
        transport = ASGITransport(app=configured)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac


async def test_faults_setting_is_active_after_startup(
    configured_client: AsyncClient,
    auth_headers: dict[str, str],
    respx_mock: respx.MockRouter,
) -> None:
    upstream = mock_chat_upstream(respx_mock, {SECONDARY: ok_response()})

    resp = await configured_client.post(ENDPOINT, json=REQUEST, headers=auth_headers)

    _assert_served_by(resp, SECONDARY_DEPLOYMENT, attempts=2)
    assert upstream.calls_for(PRIMARY) == 0


async def test_faults_setting_with_unknown_deployment_fails_startup(
    monkeypatch: pytest.MonkeyPatch, test_settings: Settings
) -> None:
    app = _app_with_faults_env(monkeypatch, test_settings, '{"nope": {"status_code": 503}}')

    with pytest.raises(ValueError, match="unknown deployments: nope"):
        async with app.router.lifespan_context(app):
            pytest.fail("lifespan must not start with an unknown deployment in FAULTS")
