"""Shared test helpers (assertions and fixture types)."""

from typing import Protocol

from httpx import Response

from app.db import ApiKey


class CreateApiKey(Protocol):
    """Signature of the create_api_key factory fixture."""

    async def __call__(self, name: str = "test-key") -> tuple[ApiKey, str]: ...


def assert_openai_error(resp: Response, status: int, error_type: str) -> dict[str, object]:
    """Assert resp is an OpenAI-format error with the given status/type; return the error."""
    assert resp.status_code == status
    body = resp.json()
    assert set(body) == {"error"}
    error = body["error"]
    assert set(error) == {"message", "type", "param", "code"}
    assert isinstance(error["message"], str) and error["message"]
    assert error["type"] == error_type
    return dict(error)
