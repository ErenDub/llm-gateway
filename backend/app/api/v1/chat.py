"""OpenAI-compatible chat completions endpoint."""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.api.deps import get_catalog, get_providers, require_api_key
from app.api.errors import invalid_request
from app.catalog import Catalog
from app.providers.registry import ProviderRegistry
from app.schemas.openai import ChatCompletionRequest
from app.services.chat import complete_chat

DEPLOYMENT_HEADER = "X-Gateway-Deployment"
STREAMING_UNSUPPORTED_MESSAGE = "Streaming is not supported yet"

router = APIRouter(prefix="/v1", tags=["chat"], dependencies=[Depends(require_api_key)])

CatalogDep = Annotated[Catalog, Depends(get_catalog)]
ProvidersDep = Annotated[ProviderRegistry, Depends(get_providers)]


@router.post("/chat/completions")
async def create_chat_completion(
    request: ChatCompletionRequest, catalog: CatalogDep, providers: ProvidersDep
) -> JSONResponse:
    """Proxy a chat completion; the serving deployment is in X-Gateway-Deployment."""
    # Temporary: streaming requests are rejected until the streaming commit
    # replaces this guard with the SSE code path.
    if request.stream:
        raise invalid_request(STREAMING_UNSUPPORTED_MESSAGE, param="stream")
    body, deployment = await complete_chat(request, catalog, providers)
    return JSONResponse(content=body, headers={DEPLOYMENT_HEADER: deployment.name})
