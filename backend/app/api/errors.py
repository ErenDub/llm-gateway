import logging
from collections.abc import Sequence
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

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
    return GatewayError(500, "Internal server error", "server_error").to_response()


def register_exception_handlers(app: FastAPI) -> None:
    """Render every error as an OpenAI-compatible JSON body."""
    app.add_exception_handler(GatewayError, _handle_gateway_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(Exception, _handle_unexpected)
