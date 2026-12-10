"""Pure helpers for gateway API keys.

Keys are shown to the user once and stored only as an HMAC-SHA256 digest
keyed with a server-side pepper. This module has no settings or DB access.
"""

import hashlib
import hmac
import secrets

KEY_PREFIX = "gw_"
DISPLAY_PREFIX_LENGTH = 12
_TOKEN_BYTES = 32
# token_urlsafe(32) yields 43 chars; allow some slack for future formats.
MIN_KEY_LENGTH = len(KEY_PREFIX) + 32
MAX_KEY_LENGTH = len(KEY_PREFIX) + 128


def generate_key() -> str:
    """Return a new random API key with the gateway prefix."""
    return KEY_PREFIX + secrets.token_urlsafe(_TOKEN_BYTES)


def hash_key(key: str, pepper: str) -> str:
    """Return the HMAC-SHA256 hex digest (64 chars) of ``key`` keyed by ``pepper``."""
    if not pepper:
        raise ValueError("pepper must not be empty")
    return hmac.new(pepper.encode(), key.encode(), hashlib.sha256).hexdigest()


def display_prefix(key: str) -> str:
    """Return the non-secret leading part of a key, safe to store and display."""
    return key[:DISPLAY_PREFIX_LENGTH]


def looks_like_key(value: str) -> bool:
    """Return True if ``value`` has the gateway prefix and a plausible length."""
    return value.startswith(KEY_PREFIX) and MIN_KEY_LENGTH <= len(value) <= MAX_KEY_LENGTH


def safe_equals(a: str, b: str) -> bool:
    """Compare two strings in constant time."""
    return hmac.compare_digest(a.encode(), b.encode())
