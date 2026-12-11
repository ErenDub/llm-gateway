import pytest

from app.api.errors import gateway_error_from_provider
from app.providers.base import ErrorKind, ProviderError

UPSTREAM_KEY = "sk-upstream-secret-key"
UPSTREAM_MESSAGE = "model field is invalid"
LEAKY_MESSAGE = f"Traceback (most recent call last): bad key {UPSTREAM_KEY}"


def _err(kind: ErrorKind, status: int | None, message: str) -> ProviderError:
    return ProviderError(provider="kodik", kind=kind, message=message, status_code=status)


@pytest.mark.parametrize("status", [400, 404, 422])
def test_client_errors_pass_through_upstream_message(status: int) -> None:
    error = gateway_error_from_provider(_err("http", status, UPSTREAM_MESSAGE))

    assert error.status_code == status
    assert error.type == "invalid_request_error"
    assert error.message == UPSTREAM_MESSAGE
    assert error.code is None


@pytest.mark.parametrize(
    ("kind", "upstream_status", "status", "type_", "code"),
    [
        ("http", 401, 502, "server_error", "upstream_auth_error"),
        ("http", 403, 502, "server_error", "upstream_auth_error"),
        ("http", 402, 502, "server_error", "upstream_insufficient_credits"),
        ("http", 429, 429, "rate_limit_error", None),
        ("http", 500, 502, "server_error", "upstream_error"),
        ("http", 502, 502, "server_error", "upstream_error"),
        ("http", 503, 503, "server_error", "upstream_unavailable"),
        ("http", 504, 504, "server_error", "upstream_timeout"),
        ("timeout", None, 504, "server_error", "upstream_timeout"),
        ("connection", None, 502, "server_error", "upstream_connection_error"),
        ("http", 418, 502, "server_error", "upstream_error"),
        ("http", 501, 502, "server_error", "upstream_error"),
        ("http", None, 502, "server_error", "upstream_error"),
    ],
)
def test_upstream_errors_map_to_fixed_messages(
    kind: ErrorKind, upstream_status: int | None, status: int, type_: str, code: str | None
) -> None:
    error = gateway_error_from_provider(_err(kind, upstream_status, LEAKY_MESSAGE))

    assert error.status_code == status
    assert error.type == type_
    assert error.code == code
    assert UPSTREAM_KEY not in error.message
    assert "Traceback" not in error.message


@pytest.mark.parametrize("upstream_status", [401, 403])
def test_upstream_auth_error_message(upstream_status: int) -> None:
    error = gateway_error_from_provider(_err("http", upstream_status, LEAKY_MESSAGE))

    assert error.message == "The gateway could not authenticate with the upstream provider."
