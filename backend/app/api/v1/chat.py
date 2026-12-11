"""OpenAI-compatible chat completions endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthenticatedKey, get_request_id, get_router, require_api_key
from app.api.errors import invalid_request
from app.db.session import get_session
from app.routing import Router
from app.schemas.openai import ChatCompletionRequest
from app.services.chat import ATTEMPTS_HEADER, complete_chat

DEPLOYMENT_HEADER = "X-Gateway-Deployment"
STREAMING_UNSUPPORTED_MESSAGE = "Streaming is not supported yet"

router = APIRouter(prefix="/v1", tags=["chat"], dependencies=[Depends(require_api_key)])

RouterDep = Annotated[Router, Depends(get_router)]
RequestIdDep = Annotated[str, Depends(get_request_id)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
ApiKeyDep = Annotated[AuthenticatedKey, Depends(require_api_key)]


@router.post("/chat/completions")
async def create_chat_completion(
    request: ChatCompletionRequest,
    router_: RouterDep,
    session: SessionDep,
    api_key: ApiKeyDep,
    request_id: RequestIdDep,
) -> JSONResponse:
    """Proxy a chat completion with gateway-side fallback.

    The serving deployment is in X-Gateway-Deployment; X-Gateway-Attempts counts the
    upstream calls made (also sent on routing errors).
    """
    # Temporary: streaming requests are rejected until the streaming commit
    # replaces this guard with the SSE code path.
    if request.stream:
        raise invalid_request(STREAMING_UNSUPPORTED_MESSAGE, param="stream")
    body, deployment, attempts = await complete_chat(request, router_, session, api_key, request_id)
    headers = {DEPLOYMENT_HEADER: deployment.name, ATTEMPTS_HEADER: str(len(attempts))}
    return JSONResponse(content=body, headers=headers)
