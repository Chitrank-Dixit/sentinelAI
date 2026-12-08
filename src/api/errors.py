"""Standardized SPEC-008 API error types and FastAPI exception handlers."""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.schemas.api import ApiErrorBody, ApiErrorDetail, ApiErrorResponse, ApiMeta

_STATUS_CODE_DEFAULTS: dict[int, tuple[str, bool]] = {
    400: ("bad_request", False),
    401: ("unauthenticated", False),
    403: ("forbidden", False),
    404: ("not_found", False),
    409: ("conflict", False),
    412: ("precondition_failed", False),
    413: ("payload_too_large", False),
    415: ("unsupported_media_type", False),
    422: ("validation_error", False),
    428: ("precondition_required", False),
    429: ("rate_limit_exceeded", True),
    500: ("internal_error", True),
    502: ("bad_gateway", True),
    503: ("service_unavailable", True),
    504: ("gateway_timeout", True),
}


class ApiError(Exception):
    """Structured domain/API error mapped to SPEC-008 ApiErrorResponse."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        details: list[ApiErrorDetail] | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        _, default_retryable = _STATUS_CODE_DEFAULTS.get(status_code, ("error", False))
        self.retryable = default_retryable if retryable is None else retryable


def build_api_meta(request: Request) -> ApiMeta:
    """Extract request_id and correlation_id from request state or headers."""
    request_id = (
        getattr(request.state, "request_id", None)
        or request.headers.get("X-Request-ID")
        or "req-unknown"
    )
    correlation_id = (
        getattr(request.state, "correlation_id", None)
        or request.headers.get("X-Correlation-ID")
        or request_id
    )
    return ApiMeta(request_id=request_id, correlation_id=correlation_id)


def is_spec008_path(path: str) -> bool:
    """Return True for SPEC-008 versioned routes and /ready."""
    return path.startswith("/api/v1") or path.startswith("/internal/v1") or path == "/ready"


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    *,
    details: list[ApiErrorDetail] | None = None,
    retryable: bool = False,
) -> JSONResponse:
    payload = ApiErrorResponse(
        error=ApiErrorBody(
            code=code,
            message=message,
            details=details or [],
            retryable=retryable,
        ),
        meta=build_api_meta(request),
    )
    return JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))


def register_spec008_error_handlers(app: FastAPI) -> None:
    """Register SPEC-008 error handlers scoped to /api/v1, /internal/v1, and /ready."""

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(
            request,
            exc.status_code,
            exc.code,
            exc.message,
            details=exc.details,
            retryable=exc.retryable,
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        if not is_spec008_path(request.url.path):
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        default_code, default_retryable = _STATUS_CODE_DEFAULTS.get(
            exc.status_code, ("http_error", False)
        )
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return _error_response(
            request,
            exc.status_code,
            default_code,
            message,
            retryable=default_retryable,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        if not is_spec008_path(request.url.path):
            return JSONResponse(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                content={"detail": exc.errors()},
            )
        details: list[ApiErrorDetail] = []
        for err in exc.errors():
            loc = ".".join(str(part) for part in err.get("loc", ()))
            details.append(
                ApiErrorDetail(
                    field=loc or None,
                    code=str(err.get("type", "validation_error")),
                    message=str(err.get("msg", "Invalid field value.")),
                )
            )
        return _error_response(
            request,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "validation_error",
            "The request contains invalid fields.",
            details=details,
            retryable=False,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            request,
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "An unexpected internal error occurred.",
            retryable=True,
        )
