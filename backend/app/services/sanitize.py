"""Rebuild upstream payloads from an allowlist so only OpenAI fields reach clients.

Upstream (KodikRouter) adds non-OpenAI keys such as provider, openrouter_metadata,
native_finish_reason and usage.cost. Every function here copies only known keys,
so anything unknown is dropped by construction. The response "model" is always
replaced with the public alias so deployments stay hidden.
"""

from typing import Any

_USAGE_KEYS = (
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "prompt_tokens_details",
    "completion_tokens_details",
)
_PASSTHROUGH_KEYS = ("id", "object", "created")
_TRAILING_KEYS = ("system_fingerprint", "service_tier")
_COMPLETION_CHOICE_KEYS = ("index", "message", "finish_reason", "logprobs")
_CHUNK_CHOICE_KEYS = ("index", "delta", "finish_reason", "logprobs")


def _pick(source: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: source[key] for key in keys if key in source}


def _pick_choices(raw: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    return [_pick(choice, keys) for choice in raw if isinstance(choice, dict)]


def _envelope(body: dict[str, Any], alias: str, choice_keys: tuple[str, ...]) -> dict[str, Any]:
    """Common top-level fields shared by completions and chunks."""
    return {
        **_pick(body, _PASSTHROUGH_KEYS),
        "model": alias,
        "choices": _pick_choices(body.get("choices"), choice_keys),
        **_pick(body, _TRAILING_KEYS),
    }


def hide_model_id(message: str, model_id: str, alias: str) -> str:
    """Replace a deployment's upstream model id in an upstream message with the alias."""
    return message.replace(model_id, alias)


def sanitize_usage(usage: dict[str, Any]) -> dict[str, Any]:
    """Keep only OpenAI token counts; drop cost, cost_details, is_byok and the rest."""
    return _pick(usage, _USAGE_KEYS)


def sanitize_completion(body: dict[str, Any], alias: str) -> dict[str, Any]:
    """Rebuild a non-streaming chat completion with OpenAI fields only."""
    result = _envelope(body, alias, _COMPLETION_CHOICE_KEYS)
    usage = body.get("usage")
    if isinstance(usage, dict):
        result["usage"] = sanitize_usage(usage)
    return result


def sanitize_chunk(chunk: dict[str, Any], alias: str, include_usage: bool) -> list[dict[str, Any]]:
    """Rebuild a stream chunk as the chunks to send, which may be none.

    OpenAI sends requested usage on a chunk of its own with empty ``choices``, so an
    upstream chunk carrying both becomes two: the choices, then the usage.
    """
    result = _envelope(chunk, alias, _CHUNK_CHOICE_KEYS)
    out = [result] if result["choices"] else []
    usage = chunk.get("usage") if include_usage else None
    if isinstance(usage, dict):
        out.append({**result, "choices": [], "usage": sanitize_usage(usage)})
    return out
