from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, StringConstraints

from app.db.models import ApiKey
from app.schemas.common import NO_CONTROL_CHARACTERS

KeyName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    NO_CONTROL_CHARACTERS,
]
KeyStatus = Literal["active", "revoked"]


class CreateKeyRequest(BaseModel):
    name: KeyName


class ApiKeyOut(BaseModel):
    """Public view of an API key. Never exposes the key hash."""

    id: UUID
    name: str
    prefix: str
    status: KeyStatus
    created_at: datetime
    last_used_at: datetime | None
    revoked_at: datetime | None

    @classmethod
    def from_model(cls, api_key: ApiKey) -> "ApiKeyOut":
        return ApiKeyOut(
            id=api_key.id,
            name=api_key.name,
            prefix=api_key.key_prefix,
            status="revoked" if api_key.revoked_at is not None else "active",
            created_at=api_key.created_at,
            last_used_at=api_key.last_used_at,
            revoked_at=api_key.revoked_at,
        )


class CreatedApiKey(ApiKeyOut):
    """Returned once on creation; `key` is the plain key and is never shown again."""

    key: str


class ApiKeyList(BaseModel):
    data: list[ApiKeyOut]
