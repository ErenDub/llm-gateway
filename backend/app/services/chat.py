"""Non-streaming chat completion routed across the deployments of a model alias."""

from typing import Any

from pydantic import ValidationError

from app.api.errors import (
    PASSTHROUGH_STATUSES,
    GatewayError,
    gateway_error_from_provider,
    upstream_error,
)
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


def _gateway_error_from_routing(exc: RoutingFailed, alias: str) -> GatewayError:
    """Map a routing failure to the client error, hiding the upstream model_id.

    Forwarded upstream messages (400/404/422) may name the deployment's model_id;
    it is replaced with the public alias so deployments stay hidden.
    """
    error = gateway_error_from_provider(exc.error)
    if exc.attempts and exc.error.status_code in PASSTHROUGH_STATUSES:
        model_id = exc.attempts[-1].model_id
        error.message = error.message.replace(model_id, alias)
    error.headers = {**(error.headers or {}), **_attempts_headers(exc.attempts)}
    return error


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
        raise _gateway_error_from_routing(exc, request.model) from exc
    _validate_response(result.response, result.attempts)
    return {**result.response, "model": request.model}, result.deployment, result.attempts
