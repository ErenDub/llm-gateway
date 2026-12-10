"""Admin endpoints for managing gateway API keys."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.api.errors import not_found
from app.config import Settings, get_settings
from app.db.session import get_session
from app.schemas.keys import ApiKeyList, ApiKeyOut, CreatedApiKey, CreateKeyRequest
from app.services import api_keys

KEY_NOT_FOUND_MESSAGE = "API key not found"

router = APIRouter(
    prefix="/admin/keys", tags=["admin: keys"], dependencies=[Depends(require_admin)]
)

SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@router.post("", response_model=CreatedApiKey, status_code=status.HTTP_201_CREATED)
async def create_key(
    body: CreateKeyRequest, response: Response, session: SessionDep, settings: SettingsDep
) -> CreatedApiKey:
    """Create a key. The plain key is returned only in this response."""
    pepper = settings.key_pepper.get_secret_value()
    api_key, plain_key = await api_keys.create_key(session, body.name, pepper)
    response.headers["Cache-Control"] = "no-store"
    return CreatedApiKey(**ApiKeyOut.from_model(api_key).model_dump(), key=plain_key)


@router.get("", response_model=ApiKeyList)
async def list_keys(session: SessionDep) -> ApiKeyList:
    """List all keys, newest first."""
    keys = await api_keys.list_keys(session)
    return ApiKeyList(data=[ApiKeyOut.from_model(k) for k in keys])


@router.delete("/{key_id}", response_model=ApiKeyOut)
async def revoke_key(key_id: uuid.UUID, session: SessionDep) -> ApiKeyOut:
    """Revoke a key (idempotent)."""
    api_key = await api_keys.revoke_key(session, key_id)
    if api_key is None:
        raise not_found(KEY_NOT_FOUND_MESSAGE)
    return ApiKeyOut.from_model(api_key)
