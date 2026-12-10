import re

import pytest

from app.security.keys import (
    KEY_PREFIX,
    display_prefix,
    generate_key,
    hash_key,
    looks_like_key,
    safe_equals,
)

PEPPER = "test-pepper"


def test_generated_key_has_prefix() -> None:
    assert generate_key().startswith("gw_")
    assert KEY_PREFIX == "gw_"


def test_generated_keys_are_unique() -> None:
    keys = {generate_key() for _ in range(1000)}
    assert len(keys) == 1000


def test_generated_keys_look_like_keys() -> None:
    assert all(looks_like_key(generate_key()) for _ in range(1000))


def test_hash_key_is_deterministic() -> None:
    key = generate_key()
    assert hash_key(key, PEPPER) == hash_key(key, PEPPER)


def test_hash_key_is_64_hex_chars() -> None:
    assert re.fullmatch(r"[0-9a-f]{64}", hash_key(generate_key(), PEPPER))


def test_hash_key_differs_for_different_keys() -> None:
    assert hash_key(generate_key(), PEPPER) != hash_key(generate_key(), PEPPER)


def test_hash_key_differs_for_different_peppers() -> None:
    key = generate_key()
    assert hash_key(key, "pepper-a") != hash_key(key, "pepper-b")


def test_hash_key_rejects_empty_pepper() -> None:
    with pytest.raises(ValueError):
        hash_key(generate_key(), "")


def test_display_prefix_length() -> None:
    key = generate_key()
    assert len(display_prefix(key)) == 12
    assert key.startswith(display_prefix(key))


@pytest.mark.parametrize("value", ["", "sk-abc", "gw_"])
def test_looks_like_key_rejects_invalid(value: str) -> None:
    assert not looks_like_key(value)


def test_safe_equals() -> None:
    digest = hash_key(generate_key(), PEPPER)
    assert safe_equals(digest, digest)
    assert not safe_equals(digest, hash_key(generate_key(), PEPPER))
    assert not safe_equals("abc", "abcd")
