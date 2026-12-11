"""Non-streaming chat completion against the deployments of a model alias."""

from typing import Any

from pydantic import ValidationError

from app.api.errors import gateway_error_from_provider, upstream_error
from app.catalog import Catalog
from app.catalog.models import Deployment
from app.providers.base import ProviderError
from app.providers.registry import ProviderRegistry
from app.schemas.openai import ChatCompletionRequest, ChatCompletionResponse

MALFORMED_RESPONSE_MESSAGE = "Malformed response from upstream"


def _validate_response(body: dict[str, Any]) -> None:
    """Raise 502 upstream_error if the upstream body is not a chat completion."""
    try:
        ChatCompletionResponse.model_validate(body)
    except ValidationError as exc:
        raise upstream_error(MALFORMED_RESPONSE_MESSAGE) from exc


async def complete_chat(
    request: ChatCompletionRequest, catalog: Catalog, providers: ProviderRegistry
) -> tuple[dict[str, Any], Deployment]:
    """Run a chat completion and return (response body, serving deployment).

    Unknown aliases raise model_not_found (404) before any upstream call. The
    response's "model" is rewritten to the alias so deployments stay hidden.
    """
    alias = catalog.get(request.model)
    # Only the first deployment for now; gateway-side fallback is added next.
    deployment = alias.deployments[0]
    provider = providers.get(deployment.provider)
    try:
        body = await provider.chat(deployment.model_id, request.to_upstream_payload())
    except ProviderError as err:
        raise gateway_error_from_provider(err) from err
    _validate_response(body)
    return {**body, "model": alias.name}, deployment
