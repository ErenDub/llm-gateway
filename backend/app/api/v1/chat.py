"""OpenAI-compatible chat completions endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.deps import AuthenticatedKey, get_request_id, get_router, require_api_key
from app.db.session import get_session, get_session_factory
from app.routing import Router, start_timer
from app.schemas.openai import ChatCompletionRequest
from app.services.chat import ATTEMPTS_HEADER, complete_chat, open_chat_stream
from app.services.streaming import StreamRelayResponse, StreamStats, stream_chunks

DEPLOYMENT_HEADER = "X-Gateway-Deployment"

router = APIRouter(prefix="/v1", tags=["chat"], dependencies=[Depends(require_api_key)])

RouterDep = Annotated[Router, Depends(get_router)]
RequestIdDep = Annotated[str, Depends(get_request_id)]
SessionDep = Annotated[AsyncSession, Depends(get_session)]
ApiKeyDep = Annotated[AuthenticatedKey, Depends(require_api_key)]
SessionFactoryDep = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]


@router.post("/chat/completions")
async def create_chat_completion(
    request: ChatCompletionRequest,
    router_: RouterDep,
    session: SessionDep,
    api_key: ApiKeyDep,
    request_id: RequestIdDep,
    session_factory: SessionFactoryDep,
) -> Response:
    """Proxy a chat completion with gateway-side fallback.

    The serving deployment is in X-Gateway-Deployment; X-Gateway-Attempts counts the
    upstream calls made (also sent on routing errors).
    """
    if request.stream:
        return await _stream_response(
            request, router_, session, session_factory, api_key, request_id
        )
    body, deployment, attempts = await complete_chat(request, router_, session, api_key, request_id)
    headers = {DEPLOYMENT_HEADER: deployment.name, ATTEMPTS_HEADER: str(len(attempts))}
    return JSONResponse(content=body, headers=headers)


async def _stream_response(
    request: ChatCompletionRequest,
    router_: Router,
    session: AsyncSession,
    session_factory: async_sessionmaker[AsyncSession],
    api_key: AuthenticatedKey,
    request_id: str,
) -> StreamingResponse:
    """Open the upstream stream (with fallback) and relay it as server-sent events.

    Routing errors surface as a normal JSON error: nothing has been sent yet.
    """
    stats = StreamStats(started_at=start_timer())
    handle = await open_chat_stream(
        request, router_, session, api_key, request_id, stats.started_at
    )
    include_usage = bool(request.stream_options and request.stream_options.include_usage)
    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        DEPLOYMENT_HEADER: handle.deployment.name,
        ATTEMPTS_HEADER: str(len(handle.attempts)),
    }
    relay = stream_chunks(
        handle,
        request.model,
        include_usage,
        request_id,
        stats,
        session_factory,
        api_key,
        request.to_upstream_payload()["messages"],
    )
    return StreamRelayResponse(relay, stats, headers)
