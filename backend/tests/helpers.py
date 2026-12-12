"""Shared test helpers (assertions and fixture types)."""

import json
from typing import Any, Protocol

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


def parse_sse(body: str) -> tuple[list[dict[str, Any]], bool, bool]:
    """Parse a server-sent-events body into ``(chunks, done_seen, anything_after_done)``.

    Every event must be exactly ``data: <single line>`` followed by a blank line.
    ``chunks`` are the JSON events before ``[DONE]``.
    """
    assert body.endswith("\n\n"), "body does not end with a complete event"
    events = body.removesuffix("\n\n").split("\n\n")
    for event in events:
        assert event.startswith("data: "), f"not a data event: {event!r}"
        assert len(event.splitlines()) == 1, f"data spans several lines: {event!r}"
    data = [event.removeprefix("data: ") for event in events]
    done_seen = "[DONE]" in data
    end = data.index("[DONE]") if done_seen else len(data)
    chunks: list[dict[str, Any]] = [json.loads(item) for item in data[:end]]
    return chunks, done_seen, end + 1 < len(data)
