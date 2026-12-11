"""Non-streaming chat completion routed across the deployments of a model alias."""

from typing import Any

from pydantic import ValidationError

from app.api.errors import gateway_error_from_provider, upstream_error
from app.catalog.models import Deployment
from app.routing import Attempt, Router, RoutingFailed
from app.schemas.openai import ChatCompletionRequest, ChatCompletionResponse

MALFORMED_RESPONSE_MESSAGE = "Malformed response from upstream"
ATTEMPTS_HEADER = "X-Gateway-Attempts"


def _attempts_headers(attempts: tuple[Attempt, ...]) -> dict[str, str]:
    return {ATTEMPTS_HEADER: str(len(attempts))}


def _validate_response(body: dict[str, Any], attempts: tuple[Attempt, ...]) -> None:
    """Raise 502 upstream_error if the upstream body is not a chat completion."""
    try:
        ChatCompletionResponse.model_validate(body)
    except ValidationError as exc:
        error = upstream_error(MALFORMED_RESPONSE_MESSAGE)
        error.headers = _attempts_headers(attempts)
        raise error from exc


async def complete_chat(
    request: ChatCompletionRequest, router: Router, request_id: str
) -> tuple[dict[str, Any], Deployment, tuple[Attempt, ...]]:
    """Run a chat completion and return (response body, serving deployment, attempts).

    Unknown aliases raise model_not_found (404) before any upstream call. The
    response's "model" is rewritten to the alias so deployments stay hidden.
    Routing failures and malformed bodies carry X-Gateway-Attempts on the error.
    """
    try:
        result = await router.chat(request.model, request.to_upstream_payload(), request_id)
    except RoutingFailed as exc:
        error = gateway_error_from_provider(exc.error)
        error.headers = {**(error.headers or {}), **_attempts_headers(exc.attempts)}
        raise error from exc
    _validate_response(result.response, result.attempts)
    return {**result.response, "model": request.model}, result.deployment, result.attempts
