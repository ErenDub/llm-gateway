import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.middleware import REQUEST_ID_HEADER, REQUEST_ID_STATE_KEY
from app.providers.base import ProviderError
from app.schemas.errors import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


class GatewayError(Exception):
    """Exception rendered as an OpenAI-compatible error response."""

    def __init__(
        self,
        status_code: int,
        message: str,
        type: str,
        param: str | None = None,
        code: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.type = type
        self.param = param
        self.code = code
        self.headers = headers

    def to_response(self) -> JSONResponse:
        body = ErrorResponse(
            error=ErrorDetail(
                message=self.message,
                type=self.type,
                param=self.param,
                code=self.code,
            )
        )
        return JSONResponse(
            status_code=self.status_code,
            content=body.model_dump(),
            headers=self.headers,
        )


def invalid_request(
    message: str, param: str | None = None, code: str | None = None
) -> GatewayError:
    return GatewayError(400, message, "invalid_request_error", param=param, code=code)


def authentication_error(message: str = "Invalid API key provided.") -> GatewayError:
    return GatewayError(401, message, "invalid_request_error", code="invalid_api_key")


def permission_denied(message: str = "Permission denied.") -> GatewayError:
    return GatewayError(403, message, "permission_error", code="permission_denied")


def not_found(message: str = "Not found.") -> GatewayError:
    return GatewayError(404, message, "invalid_request_error", code="not_found")


def model_not_found(model: str) -> GatewayError:
    return GatewayError(
        404,
        f"The model '{model}' does not exist or you do not have access to it.",
        "invalid_request_error",
        param="model",
        code="model_not_found",
    )


def rate_limited(
    message: str = "Rate limit exceeded.", headers: dict[str, str] | None = None
) -> GatewayError:
    return GatewayError(
        429, message, "rate_limit_error", code="rate_limit_exceeded", headers=headers
    )


def upstream_error(message: str = "Upstream provider error.") -> GatewayError:
    return GatewayError(502, message, "server_error", code="upstream_error")


def service_unavailable(message: str = "Service unavailable.") -> GatewayError:
    return GatewayError(503, message, "server_error", code="service_unavailable")


def gateway_timeout(message: str = "Upstream request timed out.") -> GatewayError:
    return GatewayError(504, message, "server_error", code="gateway_timeout")


PASSTHROUGH_STATUSES: frozenset[int] = frozenset({400, 404, 422})
UPSTREAM_AUTH_MESSAGE = "The gateway could not authenticate with the upstream provider."
UPSTREAM_CREDITS_MESSAGE = "The upstream provider account has insufficient credits."
UPSTREAM_RATE_LIMIT_MESSAGE = "The upstream provider is rate limiting requests. Please retry later."
UPSTREAM_ERROR_MESSAGE = "The upstream provider returned an error."
UPSTREAM_UNAVAILABLE_MESSAGE = "The upstream provider is temporarily unavailable."
UPSTREAM_TIMEOUT_MESSAGE = "The upstream provider timed out."
UPSTREAM_CONNECTION_MESSAGE = "The gateway could not connect to the upstream provider."


def _upstream_server_error(status_code: int, message: str, code: str) -> GatewayError:
    return GatewayError(status_code, message, "server_error", code=code)


def _gateway_error_from_status(status: int | None, upstream_message: str) -> GatewayError:
    if status in PASSTHROUGH_STATUSES:
        return GatewayError(status, upstream_message, "invalid_request_error")
    if status in (401, 403):
        return _upstream_server_error(502, UPSTREAM_AUTH_MESSAGE, "upstream_auth_error")
    if status == 402:
        return _upstream_server_error(
            502, UPSTREAM_CREDITS_MESSAGE, "upstream_insufficient_credits"
        )
    if status == 429:
        return GatewayError(429, UPSTREAM_RATE_LIMIT_MESSAGE, "rate_limit_error")
    if status == 503:
        return _upstream_server_error(503, UPSTREAM_UNAVAILABLE_MESSAGE, "upstream_unavailable")
    if status == 504:
        return _upstream_server_error(504, UPSTREAM_TIMEOUT_MESSAGE, "upstream_timeout")
    # 500, 502 and any other (or missing) status.
    return _upstream_server_error(502, UPSTREAM_ERROR_MESSAGE, "upstream_error")


def gateway_error_from_provider(err: ProviderError) -> GatewayError:
    """Translate an upstream ProviderError into the error the client sees.

    Upstream 401/403 (bad or forbidden gateway key) and 402 (gateway account out of
    credits) describe a problem with the *gateway's* upstream credentials, not with
    the client's request or the client's own API key. Returning them as-is would
    tell the client its key is invalid or that it must pay, which is false and
    unfixable on its side. They therefore become 502 server errors with a distinct
    code so operators can tell them apart.

    Only the 400/404/422 rows forward the upstream message (it describes the
    client's own request). Every other row uses a fixed message, so upstream
    internals, credentials and stack traces never reach the client.
    """
    if err.kind == "timeout":
        return _upstream_server_error(504, UPSTREAM_TIMEOUT_MESSAGE, "upstream_timeout")
    if err.kind == "connection":
        return _upstream_server_error(502, UPSTREAM_CONNECTION_MESSAGE, "upstream_connection_error")
    return _gateway_error_from_status(err.status_code, err.message)


def _validation_param(loc: Sequence[int | str]) -> str | None:
    parts = list(loc)
    if parts and parts[0] == "body":
        parts = parts[1:]
    return ".".join(str(part) for part in parts) or None


def _validation_error(exc: RequestValidationError) -> GatewayError:
    errors: Sequence[Any] = exc.errors()
    if not errors:
        return invalid_request("Invalid request.")
    first = errors[0]
    msg = str(first.get("msg", "Invalid value"))
    if first.get("type") == "json_invalid":
        return invalid_request(f"Invalid JSON body: {msg}")
    param = _validation_param(first.get("loc", ()))
    message = f"{param}: {msg}" if param else msg
    return invalid_request(message, param=param)


def _http_error(exc: StarletteHTTPException) -> GatewayError:
    error_type = "server_error" if exc.status_code >= 500 else "invalid_request_error"
    return GatewayError(
        exc.status_code,
        str(exc.detail),
        error_type,
        headers=dict(exc.headers) if exc.headers else None,
    )


async def _handle_gateway_error(_request: Request, exc: Exception) -> Response:
    assert isinstance(exc, GatewayError)
    return exc.to_response()


async def _handle_http_exception(_request: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    return _http_error(exc).to_response()


async def _handle_validation_error(_request: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    return _validation_error(exc).to_response()


async def _handle_unexpected(request: Request, exc: Exception) -> Response:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    response = GatewayError(500, "Internal server error", "server_error").to_response()
    # This handler runs in ServerErrorMiddleware, outside RequestIdMiddleware,
    # so the request id header has to be attached here.
    request_id = getattr(request.state, REQUEST_ID_STATE_KEY, None)
    if request_id is not None:
        response.headers[REQUEST_ID_HEADER] = request_id
    return response


def register_exception_handlers(app: FastAPI) -> None:
    """Render every error as an OpenAI-compatible JSON body."""
    app.add_exception_handler(GatewayError, _handle_gateway_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(Exception, _handle_unexpected)
