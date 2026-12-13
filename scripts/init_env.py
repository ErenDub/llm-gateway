#!/usr/bin/env python3
"""Create .env from .env.example and generate the local secrets.

Standard library only and Python 3.9 compatible: it runs with the system python3
before anything is installed.
"""

from __future__ import annotations

import re
import secrets
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SECRET_NAMES = ("ADMIN_TOKEN", "KEY_PEPPER")
PLACEHOLDER = "change-me"
UPSTREAM_KEY_NAME = "KODIKROUTER_API_KEY"

# The value is either fully quoted or runs up to an inline comment (whitespace then "#").
_ASSIGNMENT = re.compile(
    r"(?P<prefix>\s*(?:export\s+)?(?P<name>\w+)\s*=)"
    r"""(?P<value>[ \t]*(?:"[^"]*"|'[^']*')|.*?)"""
    r"(?P<suffix>(?:[ \t]+#.*)?[ \t]*)"
    r"(?P<newline>\r?\n)?"
)


def _find(lines: list[str], name: str) -> tuple[int, re.Match[str]] | None:
    """Return the last assignment of `name` (the one that takes effect), if any."""
    for index in range(len(lines) - 1, -1, -1):
        match = _ASSIGNMENT.fullmatch(lines[index])
        if match and match["name"] == name:
            return index, match
    return None


def _value(match: re.Match[str]) -> str:
    """Return the assigned value without surrounding whitespace and quotes."""
    value = match["value"].strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _ensure_secret(lines: list[str], name: str) -> str:
    """Replace a missing or placeholder secret in `lines`; return "generated" or "kept"."""
    found = _find(lines, name)
    if found and _value(found[1]).strip() not in ("", PLACEHOLDER):
        return "kept"
    token = secrets.token_urlsafe(32)
    if found:
        index, match = found
        comment = match["suffix"] if "#" in match["suffix"] else ""
        lines[index] = f"{match['prefix']}{token}{comment}{match['newline'] or ''}"
    else:
        if lines and not lines[-1].endswith("\n"):
            lines[-1] += "\n"
        lines.append(f"{name}={token}\n")
    return "generated"


def _current(lines: list[str], name: str) -> str:
    found = _find(lines, name)
    return _value(found[1]) if found else ""


def _print_next_steps(lines: list[str]) -> None:
    print(f"\nAdmin token (use it to log in to the console): {_current(lines, 'ADMIN_TOKEN')}")
    if not _current(lines, UPSTREAM_KEY_NAME):
        print(f"{UPSTREAM_KEY_NAME} is empty: set it in .env, or chat requests will fail.")
    print("If the backend is already running, restart it to load .env (Docker: `make up`).")


def main(root: Path = ROOT) -> None:
    """Create `root`/.env if needed and fill in the secrets, leaving other lines untouched."""
    env_path = root / ".env"
    if not env_path.exists():
        shutil.copyfile(root / ".env.example", env_path)
        print("Created .env from .env.example")
    # Bytes in and out, so line endings survive unchanged.
    original = env_path.read_bytes().decode("utf-8")
    lines = original.splitlines(keepends=True)
    for name in SECRET_NAMES:
        print(f"{name}: {_ensure_secret(lines, name)}")
    updated = "".join(lines)
    if updated != original:
        env_path.write_bytes(updated.encode("utf-8"))
    _print_next_steps(lines)


if __name__ == "__main__":
    main()
