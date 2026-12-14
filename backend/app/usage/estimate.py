"""Local token estimates, for when the upstream reports no usage.

These are approximations: they use OpenAI's ``o200k_base`` encoding, while the upstream
models have their own tokenizers. If the encoding cannot be loaded (it is downloaded on
first use unless already in ``TIKTOKEN_CACHE_DIR``), a characters-per-token heuristic is
used instead: estimating must never fail a request.
"""

import logging
import math
from functools import cache
from typing import Any

import tiktoken

logger = logging.getLogger(__name__)

ENCODING_NAME = "o200k_base"
CHARS_PER_TOKEN = 4  # fallback heuristic
# tiktoken panics on very long whitespace runs, so longer text is encoded in pieces.
ENCODE_PIECE_CHARS = 50_000
# Chat framing, as OpenAI counts it for its own models.
TOKENS_PER_MESSAGE = 3
TOKENS_PER_NAME = 1
REPLY_PRIMING_TOKENS = 3


@cache
def _load_encoding() -> tiktoken.Encoding | None:
    """Load the encoding on first use; a failure is cached too, so it is warned about once."""
    try:
        return tiktoken.get_encoding(ENCODING_NAME)
    except Exception:
        logger.warning(
            "cannot load tiktoken encoding %s, estimating tokens from text length",
            ENCODING_NAME,
            exc_info=True,
        )
        return None


def estimate_output_tokens(text: str) -> int:
    """Approximate number of tokens in ``text``; 0 if it is empty."""
    encoding = _load_encoding()
    if encoding is None:
        return math.ceil(len(text) / CHARS_PER_TOKEN)
    # Ordinary: text such as "<|endoftext|>" is user input here, not a special token.
    return sum(
        len(encoding.encode_ordinary(text[start : start + ENCODE_PIECE_CHARS]))
        for start in range(0, len(text), ENCODE_PIECE_CHARS)
    )


def estimate_input_tokens(messages: list[dict[str, Any]]) -> int:
    """Approximate prompt tokens of a chat request; 0 if there are no messages.

    Counts each message's role, name and text content, plus the chat framing. Non-text
    content parts (images, audio) and tool calls are not counted.
    """
    if not messages:
        return 0
    return REPLY_PRIMING_TOKENS + sum(_message_tokens(message) for message in messages)


def _message_tokens(message: dict[str, Any]) -> int:
    tokens = TOKENS_PER_MESSAGE + estimate_output_tokens(_as_text(message.get("role")))
    name = _as_text(message.get("name"))
    if name:
        tokens += TOKENS_PER_NAME + estimate_output_tokens(name)
    return tokens + estimate_output_tokens(_content_text(message.get("content")))


def _content_text(content: object) -> str:
    """The text of a message's content: a string, or the text parts of a list."""
    if isinstance(content, list):
        return "".join(_as_text(part.get("text")) for part in content if isinstance(part, dict))
    return _as_text(content)


def _as_text(value: object) -> str:
    return value if isinstance(value, str) else ""
