"""Chat completions routed across the deployments of a model alias."""

from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Any, TypeVar
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthenticatedKey
from app.api.errors import (
    PASSTHROUGH_STATUSES,
    GatewayError,
    gateway_error_from_provider,
    upstream_error,
)
from app.catalog.models import Deployment
from app.routing import (
    Attempt,
    Router,
    RoutingFailed,
    elapsed_ms,
    start_timer,
)
from app.routing.types import StreamHandle
from app.schemas.openai import ChatCompletionRequest, ChatCompletionResponse
from app.services.sanitize import hide_model_id, sanitize_completion
from app.usage import UsageRecord, safe_record_usage, usage_from_response

MALFORMED_RESPONSE_MESSAGE = "Malformed response from upstream"
ATTEMPTS_HEADER = "X-Gateway-Attempts"

_Routed = TypeVar("_Routed")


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


def gateway_error_from_routing(exc: RoutingFailed, alias: str) -> GatewayError:
    """Map a routing failure to the client error, hiding the upstream model_id.

    Forwarded upstream messages (400/404/422) may name the deployment's model_id;
    it is replaced with the public alias so deployments stay hidden.
    """
    error = gateway_error_from_provider(exc.error)
    if exc.attempts and exc.error.status_code in PASSTHROUGH_STATUSES:
        model_id = exc.attempts[-1].model_id
        error.message = hide_model_id(error.message, model_id, alias)
    error.headers = {**(error.headers or {}), **_attempts_headers(exc.attempts)}
    return error


@dataclass(frozen=True, slots=True)
class _UsageContext:
    """Per-request data shared by every usage record written for one chat call."""

    session: AsyncSession
    api_key_id: UUID
    request_id: UUID
    alias: str
    stream: bool
    started: float

    async def record_success(
        self, deployment: Deployment, body: dict[str, Any], attempts: tuple[Attempt, ...]
    ) -> None:
        input_tokens, output_tokens = usage_from_response(body)
        await self._record(200, deployment, None, attempts, input_tokens, output_tokens)

    async def record_error(self, error: GatewayError, attempts: tuple[Attempt, ...]) -> None:
        await self._record(error.status_code, None, error, attempts, 0, 0)

    async def _record(
        self,
        status_code: int,
        deployment: Deployment | None,
        error: GatewayError | None,
        attempts: tuple[Attempt, ...],
        input_tokens: int,
        output_tokens: int,
    ) -> None:
        record = UsageRecord(
            request_id=self.request_id,
            api_key_id=self.api_key_id,
            alias=self.alias,
            stream=self.stream,
            status_code=status_code,
            final_deployment=deployment,
            error_type=(error.code or error.type) if error is not None else None,
            error_message=error.message if error is not None else None,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=elapsed_ms(self.started),
            attempts=attempts,
        )
        await safe_record_usage(self.session, record)


async def _record_routing_failure(
    routing: Awaitable[_Routed], alias: str, usage: _UsageContext
) -> _Routed:
    """Await a router call, recording usage and re-raising on any client-facing error."""
    try:
        return await routing
    except RoutingFailed as exc:
        error = gateway_error_from_routing(exc, alias)
        await usage.record_error(error, exc.attempts)
        raise error from exc
    except GatewayError as error:  # model_not_found: raised before any upstream call
        await usage.record_error(error, ())
        raise


async def open_chat_stream(
    request: ChatCompletionRequest,
    router: Router,
    session: AsyncSession,
    api_key: AuthenticatedKey,
    request_id: str,
    started: float,
) -> StreamHandle:
    """Open a streaming completion, recording usage only if it fails before the stream.

    Failures are recorded and raised as in ``complete_chat``. A returned handle is not
    recorded here: ``stream_chunks`` does that when the stream ends.
    """
    usage = _UsageContext(
        session=session,
        api_key_id=api_key.id,
        request_id=UUID(request_id),
        alias=request.model,
        stream=True,
        started=started,
    )
    routing = router.open_stream(request.model, request.to_upstream_payload(), request_id)
    return await _record_routing_failure(routing, request.model, usage)


async def complete_chat(
    request: ChatCompletionRequest,
    router: Router,
    session: AsyncSession,
    api_key: AuthenticatedKey,
    request_id: str,
) -> tuple[dict[str, Any], Deployment, tuple[Attempt, ...]]:
    """Run a chat completion and return (response body, serving deployment, attempts).

    Unknown aliases raise model_not_found (404) before any upstream call. The
    response is rebuilt from an OpenAI allowlist with "model" set to the alias,
    so deployments and upstream-only fields stay hidden; usage is recorded from
    the raw upstream body.
    Routing failures and malformed bodies carry X-Gateway-Attempts on the error.
    Every outcome (success or client-facing error) is recorded as usage, fail-open.
    """
    usage = _UsageContext(
        session=session,
        api_key_id=api_key.id,
        request_id=UUID(request_id),
        alias=request.model,
        stream=request.stream,
        started=start_timer(),
    )
    result = await _record_routing_failure(
        router.chat(request.model, request.to_upstream_payload(), request_id), request.model, usage
    )
    try:
        _validate_response(result.response, result.attempts)
    except GatewayError as error:
        await usage.record_error(error, result.attempts)
        raise
    await usage.record_success(result.deployment, result.response, result.attempts)
    return sanitize_completion(result.response, request.model), result.deployment, result.attempts
