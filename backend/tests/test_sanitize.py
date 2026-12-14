"""Allowlist sanitizing of upstream completions, stream chunks and usage."""

import json
from pathlib import Path
from typing import Any

import pytest

from app.services.sanitize import sanitize_chunk, sanitize_completion, sanitize_usage

SAMPLES_PATH = Path(__file__).parent / "fixtures" / "kodikrouter_samples.json"
ALIAS = "gpt-4o-mini"
FORBIDDEN_KEYS = frozenset(
    {"provider", "openrouter_metadata", "native_finish_reason", "cost", "cost_details", "is_byok"}
)


@pytest.fixture(scope="module")
def samples() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(SAMPLES_PATH.read_text())
    return data


def _all_keys(value: Any) -> set[str]:
    """Every dict key at any depth of a JSON-like value."""
    if isinstance(value, dict):
        nested = (_all_keys(item) for item in value.values())
        return set(value).union(*nested)
    if isinstance(value, list):
        return set().union(*(_all_keys(item) for item in value))
    return set()


def _assert_clean(payload: dict[str, Any]) -> None:
    assert not _all_keys(payload) & FORBIDDEN_KEYS
    assert payload["model"] == ALIAS


def test_completion_drops_upstream_fields(samples: dict[str, dict[str, Any]]) -> None:
    result = sanitize_completion(samples["non_stream_response"], ALIAS)

    _assert_clean(result)
    assert set(result) == {
        "id",
        "object",
        "created",
        "model",
        "choices",
        "usage",
        "system_fingerprint",
    }
    assert result["choices"][0]["message"]["content"] == "Hello! How can I help you today?"
    assert result["choices"][0]["finish_reason"] == "stop"
    assert result["usage"]["total_tokens"] == 18


def test_completion_does_not_mutate_input(samples: dict[str, dict[str, Any]]) -> None:
    raw = samples["non_stream_response"]
    sanitize_completion(raw, ALIAS)

    assert raw["usage"]["cost"] == 0.0000067
    assert raw["model"] == "openai/gpt-4o-mini"


@pytest.mark.parametrize("include_usage", [True, False])
def test_stream_chunk_keeps_delta(samples: dict[str, dict[str, Any]], include_usage: bool) -> None:
    [result] = sanitize_chunk(samples["stream_chunk"], ALIAS, include_usage)

    _assert_clean(result)
    assert result["choices"] == [
        {
            "index": 0,
            "delta": {"role": "assistant", "content": "Hello"},
            "finish_reason": None,
            "logprobs": None,
        }
    ]
    assert "usage" not in result


def test_finish_chunk_keeps_finish_reason(samples: dict[str, dict[str, Any]]) -> None:
    [result] = sanitize_chunk(samples["finish_chunk"], ALIAS, include_usage=False)

    _assert_clean(result)
    assert result["choices"][0]["finish_reason"] == "stop"


def test_final_chunk_with_usage_is_split_when_requested(
    samples: dict[str, dict[str, Any]],
) -> None:
    raw = samples["final_chunk_with_usage"]

    choices_chunk, usage_chunk = sanitize_chunk(raw, ALIAS, include_usage=True)

    _assert_clean(choices_chunk)
    _assert_clean(usage_chunk)
    assert "usage" not in choices_chunk
    assert choices_chunk["choices"][0]["finish_reason"] == "stop"
    assert usage_chunk["choices"] == []
    for key in ("id", "object", "created", "model"):
        assert usage_chunk[key] == choices_chunk[key]
    assert usage_chunk["usage"] == {
        "prompt_tokens": 9,
        "completion_tokens": 9,
        "total_tokens": 18,
        "prompt_tokens_details": {"cached_tokens": 0, "audio_tokens": 0},
        "completion_tokens_details": {"reasoning_tokens": 0, "image_tokens": 0},
    }


def test_final_chunk_without_usage_still_yields_choices(
    samples: dict[str, dict[str, Any]],
) -> None:
    [result] = sanitize_chunk(samples["final_chunk_with_usage"], ALIAS, include_usage=False)

    _assert_clean(result)
    assert "usage" not in result
    assert result["choices"][0]["finish_reason"] == "stop"


def test_usage_only_chunk_skipped_without_include_usage(
    samples: dict[str, dict[str, Any]],
) -> None:
    chunk = {**samples["final_chunk_with_usage"], "choices": []}

    assert sanitize_chunk(chunk, ALIAS, include_usage=False) == []
    [kept] = sanitize_chunk(chunk, ALIAS, include_usage=True)
    assert kept["choices"] == []
    assert kept["usage"]["total_tokens"] == 18


def test_sanitize_usage_drops_cost_fields(samples: dict[str, dict[str, Any]]) -> None:
    result = sanitize_usage(samples["non_stream_response"]["usage"])

    assert set(result) == {
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "prompt_tokens_details",
        "completion_tokens_details",
    }
