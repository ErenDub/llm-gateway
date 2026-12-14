"""Validators shared by request schemas and query parameters."""

import re

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError

CONTROL_CHARACTERS_MESSAGE = "contains invalid control characters"
# The C0 range except tab, newline and carriage return. Postgres rejects NUL in text.
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def has_control_characters(value: str) -> bool:
    return _CONTROL_CHARACTERS.search(value) is not None


def _reject_control_characters(value: str) -> str:
    if has_control_characters(value):
        raise PydanticCustomError("control_characters", CONTROL_CHARACTERS_MESSAGE)
    return value


# For user input that is stored or compared in the database. In an ``Annotated`` type it
# must come after any string constraints, or pydantic checks lengths before stripping.
NO_CONTROL_CHARACTERS = AfterValidator(_reject_control_characters)
