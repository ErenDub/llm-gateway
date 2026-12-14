"""Tests for the local token estimates."""

import logging
from collections.abc import Iterator
from typing import Any

import pytest
import tiktoken

from app.usage import estimate
from app.usage.estimate import estimate_input_tokens, estimate_output_tokens

SENTENCE = "The quick brown fox jumps over the lazy dog. "


@pytest.fixture(autouse=True)
def fresh_encoding_cache() -> Iterator[None]:
    """Make each test load the encoding itself, and leave nothing behind for others."""
    estimate._load_encoding.cache_clear()
    yield
    estimate._load_encoding.cache_clear()


@pytest.fixture
def load_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Make the encoding impossible to load; return the names that were asked for."""
    calls: list[str] = []

    def _fail(name: str) -> tiktoken.Encoding:
        calls.append(name)
        raise OSError("no network and no cache")

    monkeypatch.setattr(tiktoken, "get_encoding", _fail)
    return calls


def _user(content: Any) -> dict[str, Any]:
    return {"role": "user", "content": content}


def test_empty_input_is_zero_tokens() -> None:
    assert estimate_output_tokens("") == 0
    assert estimate_input_tokens([]) == 0


def test_output_estimate_is_roughly_proportional_to_length() -> None:
    short = estimate_output_tokens(SENTENCE * 10)
    long = estimate_output_tokens(SENTENCE * 100)

    assert short > 0
    assert 8 * short <= long <= 12 * short


def test_input_estimate_is_roughly_proportional_to_length() -> None:
    short = estimate_input_tokens([_user(SENTENCE * 10)])
    long = estimate_input_tokens([_user(SENTENCE * 100)])

    assert short > 0
    assert 7 * short <= long <= 12 * short


def test_input_estimate_adds_chat_overhead() -> None:
    one = estimate_input_tokens([_user("hi")])
    two = estimate_input_tokens([_user("hi"), _user("hi")])

    per_message = two - one
    assert per_message == 3 + estimate_output_tokens("user") + estimate_output_tokens("hi")
    assert one == per_message + 3  # reply priming


def test_name_is_counted() -> None:
    named = {**_user("hi"), "name": "alice"}

    assert estimate_input_tokens([named]) > estimate_input_tokens([_user("hi")])


def test_text_parts_are_counted_and_other_parts_are_not() -> None:
    text = {"type": "text", "text": SENTENCE}
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64," + "A" * 1000}}

    as_parts = estimate_input_tokens([_user([text, image])])

    assert as_parts == estimate_input_tokens([_user(SENTENCE)])


@pytest.mark.parametrize(
    "content", [None, [], [{"type": "text"}], [{"type": "text", "text": 5}], ["loose"]]
)
def test_unusual_content_counts_as_no_text(content: Any) -> None:
    assert estimate_input_tokens([_user(content)]) == estimate_input_tokens([_user("")])


@pytest.mark.parametrize("text", ["<|endoftext|>", "broken \ud800 surrogate"])
def test_awkward_text_does_not_raise(text: str) -> None:
    assert estimate_output_tokens(text) > 0
    assert estimate_input_tokens([_user(text)]) > 0


@pytest.mark.parametrize(("text", "tokens"), [("", 0), ("a", 1), ("abcd", 1), ("abcde", 2)])
def test_fallback_is_a_quarter_of_the_length_rounded_up(
    load_calls: list[str], text: str, tokens: int
) -> None:
    assert estimate_output_tokens(text) == tokens


def test_fallback_still_counts_messages(load_calls: list[str]) -> None:
    # 3 per message + "user" (1) + 8 characters (2), then 3 for reply priming.
    assert estimate_input_tokens([_user("abcdefgh")]) == 9


def test_failed_load_is_tried_and_warned_about_only_once(
    load_calls: list[str], caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger=estimate.__name__):
        estimate_output_tokens("one")
        estimate_output_tokens("two")
        estimate_input_tokens([_user("three")])

    assert load_calls == ["o200k_base"]
    assert [record.levelno for record in caplog.records] == [logging.WARNING]


def test_encoding_is_loaded_lazily_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real = tiktoken.get_encoding

    def _spy(name: str) -> tiktoken.Encoding:
        calls.append(name)
        return real(name)

    monkeypatch.setattr(tiktoken, "get_encoding", _spy)
    assert calls == []

    estimate_output_tokens("one")
    estimate_output_tokens("two")

    assert calls == ["o200k_base"]


def test_a_huge_whitespace_run_does_not_crash() -> None:
    # tiktoken panics (a BaseException) when given this in one piece.
    text = " " * 2_000_000

    assert estimate_output_tokens(text) > 0
    assert estimate_input_tokens([_user(text)]) > 0
