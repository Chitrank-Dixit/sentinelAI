"""FastAPI application factory and Uvicorn entrypoint for SentinelAI."""

import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry import context as otel_context
from opentelemetry.trace import SpanKind, Status, StatusCode
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.api.auth_routes import auth_router
from src.api.errors import is_spec008_path, register_spec008_error_handlers
from src.api.idempotency import IdempotencyStore
from src.api.rate_limit import RateLimitMiddleware
from src.api.routes import router
from src.api.spec008_routes import api_v1_router, internal_v1_router, spec008_probe_router
from src.config import AppConfig, compute_config_fingerprint
from src.engine.runner import InvestigationRunner
from src.llm.client import DeterministicMockModelClient, ModelClient
from src.logging_config import (
    configure_logging,
    reset_correlation_id,
    reset_log_context,
    set_correlation_id,
    set_log_context,
)
from src.persistence.database import DatabaseManager, SqlStoreBundle
from src.persistence.memory import InMemoryStoreBundle
from src.providers.registry import ProviderRegistry
from src.schemas.api import ApiErrorBody, ApiErrorResponse, ApiMeta
from src.schemas.integrations import ModelProviderView
from src.security.auth import SessionStore
from src.security.crypto import SecretCipher
from src.telemetry import TelemetryRuntime, init_telemetry


class _RequestLimitExceeded(BaseException):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class RequestLimitsMiddleware:
    """Pure ASGI middleware enforcing SPEC-008 §14.4 body, query, and media type limits."""

    def __init__(self, app: ASGIApp, max_body_bytes: int, max_query_bytes: int) -> None:
        self.app = app
        self.max_body_bytes = max_body_bytes
        self.max_query_bytes = max_query_bytes

    async def _send_error(
        self, scope: Scope, send: Send, status_code: int, code: str, message: str
    ) -> None:
        state = scope.get("state", {})
        req_id = state.get("request_id", "req-unknown")
        corr_id = state.get("correlation_id", req_id)
        payload = ApiErrorResponse(
            error=ApiErrorBody(code=code, message=message, retryable=False),
            meta=ApiMeta(request_id=req_id, correlation_id=corr_id),
        )
        resp = JSONResponse(status_code=status_code, content=payload.model_dump(mode="json"))
        await resp(scope, _noop_receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not is_spec008_path(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        if len(scope.get("query_string", b"")) > self.max_query_bytes:
            await self._send_error(
                scope, send, 400, "query_too_large", "Query string exceeds maximum allowed size."
            )
            return

        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1").strip()
            for k, v in scope.get("headers", [])
        }
        method = scope.get("method", "GET").upper()
        content_type = headers.get("content-type", "")
        media_type = content_type.split(";", 1)[0].strip().lower()

        if method in {"POST", "PUT", "PATCH"} and media_type and media_type != "application/json":
            await self._send_error(
                scope,
                send,
                415,
                "unsupported_media_type",
                "Content-Type must be application/json.",
            )
            return

        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self.max_body_bytes:
                    await self._send_error(
                        scope,
                        send,
                        413,
                        "payload_too_large",
                        "Request body exceeds maximum allowed size.",
                    )
                    return
            except ValueError:
                pass

        total_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal total_bytes
            msg = await receive()
            if msg["type"] == "http.request":
                chunk = msg.get("body", b"")
                total_bytes += len(chunk)
                if total_bytes > self.max_body_bytes:
                    raise _RequestLimitExceeded(
                        413, "payload_too_large", "Request body exceeds maximum allowed size."
                    )
                if total_bytes > 0 and method in {"POST", "PUT", "PATCH"} and not media_type:
                    raise _RequestLimitExceeded(
                        415, "unsupported_media_type", "Content-Type must be application/json."
                    )
            return msg

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracked_send)
        except _RequestLimitExceeded as exc:
            if not response_started:
                await self._send_error(scope, send, exc.status_code, exc.code, exc.message)


async def _noop_receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


class SecurityHeadersMiddleware:
    """Pure ASGI middleware appending baseline security headers without buffering SSE."""

    _HEADERS = (
        (b"x-content-type-options", b"nosniff"),
        (b"referrer-policy", b"strict-origin-when-cross-origin"),
        (b"x-frame-options", b"DENY"),
    )

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                resp_headers = list(message.get("headers", []))
                resp_headers.extend(self._HEADERS)
                message = {**message, "headers": resp_headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class CorrelationIdMiddleware:
    """Pure ASGI middleware propagating X-Correlation-ID without buffering SSE streams."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        raw_req_id = headers.get(b"x-request-id")
        raw_corr_id = headers.get(b"x-correlation-id")
        req_id = (
            raw_req_id.decode("latin-1").strip()
            if raw_req_id and raw_req_id.strip()
            else f"req-{uuid4().hex[:12]}"
        )
        corr_id = (
            raw_corr_id.decode("latin-1").strip() if raw_corr_id and raw_corr_id.strip() else req_id
        )
        scope.setdefault("state", {})
        scope["state"]["request_id"] = req_id
        scope["state"]["correlation_id"] = corr_id
        token = set_correlation_id(corr_id)

        async def send_with_correlation(message: Message) -> None:
            if message["type"] == "http.response.start":
                resp_headers = list(message.get("headers", []))
                resp_headers.append((b"x-request-id", req_id.encode("latin-1")))
                resp_headers.append((b"x-correlation-id", corr_id.encode("latin-1")))
                message = {**message, "headers": resp_headers}
            await send(message)

        log_tokens = set_log_context(request_id=req_id)
        try:
            await self.app(scope, receive, send_with_correlation)
        finally:
            reset_log_context(log_tokens)
            reset_correlation_id(token)


class TelemetryMiddleware:
    """Pure ASGI middleware for W3C traceparent extraction and bounded HTTP metrics (SPEC-014)."""

    def __init__(self, app: ASGIApp, telemetry: TelemetryRuntime) -> None:
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        headers = {
            k.decode("latin-1").lower(): v.decode("latin-1").strip()
            for k, v in scope.get("headers", [])
        }
        parent_ctx = self.telemetry.extract_context(headers)
        status_code = 500
        t0 = time.monotonic()

        self.telemetry.metrics.http_active.add(1, {"http.request.method": method})
        token = otel_context.attach(parent_ctx)
        try:
            with self.telemetry.tracer.start_as_current_span(
                f"HTTP {method}",
                kind=SpanKind.SERVER,
            ) as span:
                span.set_attribute("http.request.method", method)

                async def tracked_send(message: Message) -> None:
                    nonlocal status_code
                    if message["type"] == "http.response.start":
                        status_code = int(message.get("status", 500))
                    await send(message)

                try:
                    await self.app(scope, receive, tracked_send)
                except Exception as exc:
                    span.record_exception(exc)
                    span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                    raise
                finally:
                    route_obj = scope.get("route")
                    route_path = getattr(route_obj, "path", None) or "unmatched"
                    span.set_attribute("http.route", route_path)
                    span.set_attribute("http.response.status_code", status_code)
                    if status_code >= 500:
                        span.set_status(Status(StatusCode.ERROR, f"HTTP {status_code}"))
                    self.telemetry.metrics.record_http_request(
                        method=method,
                        route=route_path,
                        status_code=status_code,
                        duration_seconds=time.monotonic() - t0,
                    )
        finally:
            self.telemetry.metrics.http_active.add(-1, {"http.request.method": method})
            otel_context.detach(token)


def create_app(
    config: AppConfig | None = None,
    stores: InMemoryStoreBundle | SqlStoreBundle | None = None,
    providers: ProviderRegistry | None = None,
    model: ModelClient | None = None,
    telemetry: TelemetryRuntime | None = None,
) -> FastAPI:
    """Create and wire the FastAPI application."""
    resolved_config = config or AppConfig()
    configure_logging(
        resolved_config.log_level,
        service_name=resolved_config.otel.service_name,
        service_version=resolved_config.version,
        environment=resolved_config.app_env,
    )
    resolved_telemetry = telemetry or init_telemetry(
        resolved_config,
        use_prometheus_reader=True,
    )

    previous_keys = {
        k: v.get_secret_value() for k, v in resolved_config.encryption_previous_keys.items()
    }
    cipher = (
        SecretCipher(
            resolved_config.encryption_key.get_secret_value(),
            key_id=resolved_config.encryption_key_id,
            previous_keys=previous_keys,
        )
        if resolved_config.encryption_key is not None
        else None
    )

    db_manager: DatabaseManager | None = None
    if stores is not None:
        resolved_stores = stores
    elif resolved_config.database.url == "sqlite+aiosqlite:///:memory:":
        resolved_stores = InMemoryStoreBundle()
    else:
        db_manager = DatabaseManager(
            resolved_config.database.url,
            echo=resolved_config.database.echo,
            pool_size=resolved_config.database.pool_size,
            max_overflow=resolved_config.database.max_overflow,
            pool_timeout=resolved_config.database.pool_timeout,
            pool_recycle=resolved_config.database.pool_recycle,
        )
        resolved_stores = SqlStoreBundle(db_manager, cipher=cipher)

    config_fingerprint = compute_config_fingerprint(resolved_config)
    resolved_providers = providers or ProviderRegistry.from_config(
        resolved_config, deployment_store=resolved_stores.deployments
    )
    resolved_model = model or DeterministicMockModelClient()
    initial_model_view = ModelProviderView(
        provider=resolved_config.model.provider,
        model_name=resolved_config.model.model_name,
        base_url=resolved_config.model.base_url,
        has_api_key=resolved_config.model.api_key is not None,
        temperature=resolved_config.model.temperature,
        max_tokens=resolved_config.model.max_tokens,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if db_manager is not None:
            await db_manager.init_schema()
        app.state.config = resolved_config
        app.state.stores = resolved_stores
        app.state.providers = resolved_providers
        app.state.model_client = resolved_model
        app.state.model_config_view = initial_model_view
        app.state.idempotency_store = IdempotencyStore()
        app.state.secret_cipher = cipher
        app.state.session_store = SessionStore(
            idle_timeout_seconds=resolved_config.session_idle_timeout_seconds,
            absolute_lifetime_seconds=resolved_config.session_absolute_lifetime_seconds,
        )
        app.state.shutting_down = False
        app.state.migration_ready = True
        app.state.telemetry = resolved_telemetry
        app.state.config_fingerprint = config_fingerprint
        app.state.runner = InvestigationRunner(
            store=resolved_stores.investigations,
            providers=resolved_providers,
            model=resolved_model,
            limits=resolved_config.limits,
            event_queue_maxsize=resolved_config.event_queue_maxsize,
            event_history_maxsize=resolved_config.event_history_maxsize,
            incident_store=resolved_stores.incidents,
            service_store=resolved_stores.services,
            audit_store=resolved_stores.audit,
            config_fingerprint=config_fingerprint,
        )
        await app.state.runner.recover_interrupted(mode=resolved_config.startup_recovery_mode)
        yield
        app.state.shutting_down = True
        await app.state.runner.shutdown(grace_seconds=resolved_config.shutdown_grace_seconds)
        resolved_telemetry.shutdown()
        if db_manager is not None:
            await db_manager.close()

    app = FastAPI(
        title="SentinelAI Investigation Engine",
        version=resolved_config.version,
        lifespan=lifespan,
    )
    register_spec008_error_handlers(app)
    app.add_middleware(
        RequestLimitsMiddleware,
        max_body_bytes=resolved_config.max_request_body_bytes,
        max_query_bytes=resolved_config.max_query_bytes,
    )
    app.add_middleware(
        RateLimitMiddleware,
        auth_limit_per_minute=resolved_config.rate_limit_auth_per_minute,
        mutation_limit_per_minute=resolved_config.rate_limit_mutation_per_minute,
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(CorrelationIdMiddleware)
    app.add_middleware(TelemetryMiddleware, telemetry=resolved_telemetry)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_config.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Accept",
            "Idempotency-Key",
            "Last-Event-ID",
            "X-Request-ID",
            "X-Correlation-ID",
        ],
    )
    app.include_router(spec008_probe_router)
    app.include_router(router)
    app.include_router(auth_router)
    app.include_router(api_v1_router)
    app.include_router(internal_v1_router)
    return app


def main() -> None:
    """Run the SentinelAI FastAPI server with Uvicorn."""
    cfg = AppConfig()
    uvicorn.run(
        create_app(cfg),
        host=cfg.host,
        port=cfg.port,
        log_level=cfg.log_level.lower(),
    )


if __name__ == "__main__":
    main()
