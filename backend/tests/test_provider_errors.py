"""Tests for provider retry classification."""

import pytest

from app.providers import ErrorKind, ProviderError, is_retryable


@pytest.mark.parametrize(
    ("status_code", "kind", "expected"),
    [
        (400, "http", False),
        (401, "http", False),
        (402, "http", False),
        (403, "http", False),
        (404, "http", False),
        (429, "http", True),
        (500, "http", False),
        (502, "http", True),
        (503, "http", True),
        (504, "http", True),
        (None, "timeout", True),
        (None, "connection", True),
    ],
)
def test_is_retryable(status_code: int | None, kind: ErrorKind, expected: bool) -> None:
    assert is_retryable(status_code, kind) is expected


def test_provider_error_computes_retryable_and_str() -> None:
    err = ProviderError(provider="kodik", kind="http", message="bad gateway", status_code=502)

    assert err.retryable is True
    assert str(err) == "kodik http 502 (retryable): bad gateway"
