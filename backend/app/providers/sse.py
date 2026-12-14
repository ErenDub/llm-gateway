"""Parse an OpenAI-style Server-Sent Events stream into JSON chunks."""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

DATA_PREFIX = "data:"
DONE_MARKER = "[DONE]"
PREVIEW_LEN = 80


class SSEDecodeError(ValueError):
    """An SSE ``data:`` payload is not a valid JSON object."""


@dataclass(slots=True)
class SSEStatus:
    """What the parser saw besides the chunks; filled in while it is iterated."""

    done_seen: bool = False


def _preview(text: str) -> str:
    return text if len(text) <= PREVIEW_LEN else f"{text[:PREVIEW_LEN]}..."


def _parse_data(data: str) -> dict[str, Any]:
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError as exc:
        raise SSEDecodeError(f"Invalid JSON in SSE data: {_preview(data)!r}") from exc
    if not isinstance(parsed, dict):
        raise SSEDecodeError(f"SSE data is not a JSON object: {_preview(data)!r}")
    return parsed


async def iter_sse_json(
    lines: AsyncIterator[str], status: SSEStatus | None = None
) -> AsyncIterator[dict[str, Any]]:
    """Yield parsed JSON objects from ``data:`` lines until ``[DONE]``.

    Blank lines, ``:`` comments (keep-alives) and other SSE fields
    (``event:``, ``id:``, ``retry:``) are ignored. The iterator also ends if the
    lines run out first; ``status.done_seen`` tells the two cases apart.
    """
    async for line in lines:
        if not line.startswith(DATA_PREFIX):
            continue
        data = line[len(DATA_PREFIX) :].strip()
        if data == DONE_MARKER:
            if status is not None:
                status.done_seen = True
            return
        yield _parse_data(data)
