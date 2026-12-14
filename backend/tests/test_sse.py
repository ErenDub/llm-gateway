"""Tests for the SSE line parser."""

from collections.abc import AsyncIterator

import pytest

from app.providers.sse import SSEStatus, iter_sse_json


async def _lines(items: list[str], consumed: list[str] | None = None) -> AsyncIterator[str]:
    for item in items:
        if consumed is not None:
            consumed.append(item)
        yield item


async def _collect(items: list[str]) -> list[dict[str, object]]:
    return [chunk async for chunk in iter_sse_json(_lines(items))]


async def test_parses_normal_chunks() -> None:
    chunks = await _collect(['data: {"id": 1}', 'data: {"id": 2}', "data: [DONE]"])

    assert chunks == [{"id": 1}, {"id": 2}]


async def test_ignores_blank_lines_and_comments() -> None:
    lines = ["", 'data: {"id": 1}', "", ": keep-alive", "   ", 'data: {"id": 2}', ""]

    assert await _collect(lines) == [{"id": 1}, {"id": 2}]


async def test_ignores_other_sse_fields() -> None:
    lines = ["event: message", "id: 42", "retry: 1000", 'data: {"id": 1}']

    assert await _collect(lines) == [{"id": 1}]


async def test_done_stops_without_reading_further() -> None:
    consumed: list[str] = []
    lines = ['data: {"id": 1}', "data: [DONE]", 'data: {"id": 2}', "data: not json"]

    chunks = [c async for c in iter_sse_json(_lines(lines, consumed))]

    assert chunks == [{"id": 1}]
    assert consumed == lines[:2]


async def test_data_without_space() -> None:
    assert await _collect(['data:{"id": 1}', "data:[DONE]"]) == [{"id": 1}]


async def test_invalid_json_raises_with_preview() -> None:
    with pytest.raises(ValueError, match="not-json"):
        await _collect(["data: {not-json"])


async def test_non_object_json_raises() -> None:
    with pytest.raises(ValueError, match="not a JSON object"):
        await _collect(["data: [1, 2]"])


async def test_error_chunk_is_yielded_as_is() -> None:
    error = {"error": {"message": "upstream failed", "type": "server_error", "code": 502}}
    lines = [
        'data: {"id": 1}',
        'data: {"error": {"message": "upstream failed", "type": "server_error", "code": 502}}',
    ]

    assert await _collect(lines) == [{"id": 1}, error]


@pytest.mark.parametrize(
    ("lines", "done_seen"),
    [(['data: {"id": 1}', "data: [DONE]"], True), (['data: {"id": 1}'], False)],
    ids=["terminated", "truncated"],
)
async def test_reports_whether_done_was_seen(lines: list[str], done_seen: bool) -> None:
    status = SSEStatus()

    chunks = [chunk async for chunk in iter_sse_json(_lines(lines), status)]

    assert chunks == [{"id": 1}]
    assert status.done_seen is done_seen
