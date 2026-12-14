"""Unit tests for Router fallback across deployments (FakeProvider; no HTTP, no app)."""

import logging
from dataclasses import dataclass
from typing import Any

import pytest

from app.api.errors import GatewayError
from app.catalog import Catalog, load_catalog
from app.providers import ErrorKind, ProviderError
from app.providers.registry import KODIKROUTER, ProviderRegistry
from app.routing import Attempt, Router, RoutingFailed
from tests.conftest import TEST_CATALOG_PATH
from tests.fakes import FakeOutcome, FakeProvider

REQUEST_ID = "req-router-test"
ROUTER_LOGGER = "app.routing.router"
PAYLOAD: dict[str, Any] = {
    "model": "test-chat",
    "messages": [{"role": "user", "content": "hi"}],
    "temperature": 0.2,
    "max_tokens": 16,
}
COMPLETION: dict[str, Any] = {"id": "chatcmpl-1", "object": "chat.completion", "choices": []}

# (deployment name, upstream model id) in catalog order, from tests/fixtures/catalog.yaml.
CHAT_DEPLOYMENTS = (
    ("test-chat.primary", "vendor-a/model-1"),
    ("test-chat.secondary", "vendor-b/model-2"),
    ("test-chat.tertiary", "vendor-c/model-3"),
)
SINGLE_DEPLOYMENT = ("test-single.only", "vendor-a/model-4")


@dataclass(frozen=True)
class Expected:
    """Expected shape of one attempt: a None kind means success."""

    status_code: int | None = None
    error_kind: ErrorKind | None = None

    @property
    def ok(self) -> bool:
        return self.error_kind is None


OK = Expected(status_code=200)


def http_error(status: int) -> ProviderError:
    return ProviderError(KODIKROUTER, "http", f"upstream said {status}", status_code=status)


def timeout_error() -> ProviderError:
    return ProviderError(KODIKROUTER, "timeout", "upstream timeout: ReadTimeout")


def connection_error() -> ProviderError:
    return ProviderError(KODIKROUTER, "connection", "upstream connection error: ConnectError")


def expected_for(outcome: FakeOutcome) -> Expected:
    if isinstance(outcome, ProviderError):
        return Expected(outcome.status_code, outcome.kind)
    return OK


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog(TEST_CATALOG_PATH)


def make_router(
    catalog: Catalog, outcomes: list[FakeOutcome], deployments: tuple[tuple[str, str], ...]
) -> tuple[Router, FakeProvider]:
    """Script one outcome per deployment in order; unscripted deployments fail if called."""
    script = {
        model_id: [outcome] for (_, model_id), outcome in zip(deployments, outcomes, strict=False)
    }
    provider = FakeProvider(script, name=KODIKROUTER)
    return Router(catalog, ProviderRegistry([provider])), provider


def assert_attempts(
    attempts: tuple[Attempt, ...],
    expected: list[Expected],
    deployments: tuple[tuple[str, str], ...],
) -> None:
    assert len(attempts) == len(expected)
    for index, (attempt, want) in enumerate(zip(attempts, expected, strict=True)):
        name, model_id = deployments[index]
        assert attempt.attempt_no == index + 1
        assert attempt.deployment == name
        assert attempt.provider == KODIKROUTER
        assert attempt.model_id == model_id
        assert attempt.ok is want.ok
        assert attempt.status_code == want.status_code
        assert attempt.error_kind == want.error_kind
        assert (attempt.error_message is None) is want.ok
        assert isinstance(attempt.latency_ms, int)
        assert attempt.latency_ms >= 0


def assert_calls(
    provider: FakeProvider, called: int, deployments: tuple[tuple[str, str], ...]
) -> None:
    """The first ``called`` deployments were each called once, in order; the rest never."""
    assert [model_id for model_id, _ in provider.calls] == [m for _, m in deployments[:called]]
    for _, model_id in deployments[called:]:
        assert provider.calls_for(model_id) == 0
    payloads = [payload for _, payload in provider.calls]
    without_model = [{k: v for k, v in p.items() if k != "model"} for p in payloads]
    assert all(p == without_model[0] for p in without_model)
    assert without_model[0] == {k: v for k, v in PAYLOAD.items() if k != "model"}


def assert_fallback_warnings(caplog: pytest.LogCaptureFixture, deployment_names: list[str]) -> None:
    """Exactly one fallback WARNING per retryable failure, naming request and deployment."""
    warnings = [
        r.getMessage()
        for r in caplog.records
        if r.name == ROUTER_LOGGER and r.levelno == logging.WARNING
    ]
    assert len(warnings) == len(deployment_names)
    for message, name in zip(warnings, deployment_names, strict=True):
        assert REQUEST_ID in message
        assert f"deployment={name} " in message


@pytest.mark.parametrize(
    "failures",
    [
        pytest.param([], id="row1-200"),
        pytest.param([http_error(429)], id="row2-429-200"),
        pytest.param([http_error(502)], id="row3-502-200"),
        pytest.param([http_error(503)], id="row4-503-200"),
        pytest.param([http_error(504)], id="row5-504-200"),
        pytest.param([timeout_error()], id="row6-timeout-200"),
        pytest.param([connection_error()], id="row7-connection-200"),
        pytest.param([http_error(503), http_error(429)], id="row8-503-429-200"),
    ],
)
async def test_retryable_failures_fall_back_until_success(
    catalog: Catalog, caplog: pytest.LogCaptureFixture, failures: list[ProviderError]
) -> None:
    caplog.set_level(logging.WARNING, logger=ROUTER_LOGGER)
    outcomes: list[FakeOutcome] = [*failures, COMPLETION]
    router, provider = make_router(catalog, outcomes, CHAT_DEPLOYMENTS)

    result = await router.chat("test-chat", PAYLOAD, REQUEST_ID)

    served = len(outcomes)
    assert result.response == COMPLETION
    assert result.deployment.name == CHAT_DEPLOYMENTS[served - 1][0]
    assert_attempts(result.attempts, [expected_for(o) for o in outcomes], CHAT_DEPLOYMENTS)
    assert_calls(provider, served, CHAT_DEPLOYMENTS)
    assert_fallback_warnings(caplog, [name for name, _ in CHAT_DEPLOYMENTS[: len(failures)]])


@pytest.mark.parametrize(
    "status",
    [
        pytest.param(400, id="row9-400"),
        pytest.param(401, id="row10-401"),
        pytest.param(402, id="row11-402"),
        pytest.param(403, id="row12-403"),
        pytest.param(404, id="row13-404"),
        pytest.param(500, id="row14-500"),
    ],
)
async def test_non_retryable_error_stops_at_first_attempt(
    catalog: Catalog, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    caplog.set_level(logging.WARNING, logger=ROUTER_LOGGER)
    error = http_error(status)
    router, provider = make_router(catalog, [error], CHAT_DEPLOYMENTS)

    with pytest.raises(RoutingFailed) as exc_info:
        await router.chat("test-chat", PAYLOAD, REQUEST_ID)

    failed = exc_info.value
    assert failed.error is error
    assert (failed.error.status_code, failed.error.kind, failed.error.retryable) == (
        status,
        "http",
        False,
    )
    assert_attempts(failed.attempts, [Expected(status, "http")], CHAT_DEPLOYMENTS)
    assert_calls(provider, 1, CHAT_DEPLOYMENTS)
    assert_fallback_warnings(caplog, [])


async def test_row15_retryable_then_non_retryable_stops_at_attempt_two(
    catalog: Catalog, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=ROUTER_LOGGER)
    router, provider = make_router(catalog, [http_error(503), http_error(400)], CHAT_DEPLOYMENTS)

    with pytest.raises(RoutingFailed) as exc_info:
        await router.chat("test-chat", PAYLOAD, REQUEST_ID)

    failed = exc_info.value
    assert (failed.error.status_code, failed.error.kind, failed.error.retryable) == (
        400,
        "http",
        False,
    )
    expected = [Expected(503, "http"), Expected(400, "http")]
    assert_attempts(failed.attempts, expected, CHAT_DEPLOYMENTS)
    assert_calls(provider, 2, CHAT_DEPLOYMENTS)
    assert_fallback_warnings(caplog, ["test-chat.primary"])


async def test_row16_all_deployments_fail_with_last_error(
    catalog: Catalog, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=ROUTER_LOGGER)
    errors = [http_error(503), http_error(502), http_error(504)]
    router, provider = make_router(catalog, list(errors), CHAT_DEPLOYMENTS)

    with pytest.raises(RoutingFailed) as exc_info:
        await router.chat("test-chat", PAYLOAD, REQUEST_ID)

    failed = exc_info.value
    assert failed.error is errors[-1]
    assert (failed.error.status_code, failed.error.kind, failed.error.retryable) == (
        504,
        "http",
        True,
    )
    assert_attempts(failed.attempts, [expected_for(e) for e in errors], CHAT_DEPLOYMENTS)
    assert_calls(provider, 3, CHAT_DEPLOYMENTS)
    assert_fallback_warnings(caplog, [name for name, _ in CHAT_DEPLOYMENTS])


async def test_row19_single_deployment_alias_fails_after_one_attempt(
    catalog: Catalog, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=ROUTER_LOGGER)
    deployments = (SINGLE_DEPLOYMENT,)
    router, provider = make_router(catalog, [http_error(503)], deployments)

    with pytest.raises(RoutingFailed) as exc_info:
        await router.chat("test-single", PAYLOAD, REQUEST_ID)

    failed = exc_info.value
    assert (failed.error.status_code, failed.error.kind, failed.error.retryable) == (
        503,
        "http",
        True,
    )
    assert_attempts(failed.attempts, [Expected(503, "http")], deployments)
    assert_calls(provider, 1, deployments)
    assert_fallback_warnings(caplog, [SINGLE_DEPLOYMENT[0]])


async def test_row20_unknown_alias_is_model_not_found_without_calls(
    catalog: Catalog, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.WARNING, logger=ROUTER_LOGGER)
    router, provider = make_router(catalog, [], CHAT_DEPLOYMENTS)

    with pytest.raises(GatewayError) as exc_info:
        await router.chat("no-such-model", PAYLOAD, REQUEST_ID)

    error = exc_info.value
    assert (error.status_code, error.type, error.code, error.param) == (
        404,
        "invalid_request_error",
        "model_not_found",
        "model",
    )
    assert provider.calls == []
    assert_fallback_warnings(caplog, [])
