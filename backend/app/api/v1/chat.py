"""OpenAI-compatible chat completions endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthenticatedKey, get_request_id, get_router, require_api_key
from app.db.session import get_session
from app.routing import Router, RoutingFailed
from app.schemas.openai import ChatCompletionRequest
from app.services.chat import ATTEMPTS_HEADER, complete_chat, gateway_error_from_routing
from app.services.streaming import stream_chunks

DEPLOYMENT_HEADER = "X-Gateway-Deployment"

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
) -> Response:
    """Proxy a chat completion with gateway-side fallback.

    The serving deployment is in X-Gateway-Deployment; X-Gateway-Attempts counts the
    upstream calls made (also sent on routing errors).
    """
    if request.stream:
        return await _stream_response(request, router_, request_id)
    body, deployment, attempts = await complete_chat(request, router_, session, api_key, request_id)
    headers = {DEPLOYMENT_HEADER: deployment.name, ATTEMPTS_HEADER: str(len(attempts))}
    return JSONResponse(content=body, headers=headers)


async def _stream_response(
    request: ChatCompletionRequest, router_: Router, request_id: str
) -> StreamingResponse:
    """Open the upstream stream (with fallback) and relay it as server-sent events.

    Routing errors surface as a normal JSON error: nothing has been sent yet.
    """
    try:
        handle = await router_.open_stream(request.model, request.to_upstream_payload(), request_id)
    except RoutingFailed as exc:
        raise gateway_error_from_routing(exc, request.model) from exc
    include_usage = bool(request.stream_options and request.stream_options.include_usage)
    headers = {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        DEPLOYMENT_HEADER: handle.deployment.name,
        ATTEMPTS_HEADER: str(len(handle.attempts)),
    }
    return StreamingResponse(
        stream_chunks(handle, request.model, include_usage, request_id),
        media_type="text/event-stream",
        headers=headers,
    )
