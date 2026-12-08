"""Bounded sliding-window ASGI rate limiter (SPEC-011 §7.4, SEC-AC-028)."""

import threading
import time
from collections import OrderedDict, deque

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.schemas.api import ApiErrorBody, ApiErrorResponse, ApiMeta

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


async def _noop_receive() -> Message:
    return {"type": "http.request", "body": b"", "more_body": False}


class SlidingWindowLimiter:
    """Thread-safe bounded LRU sliding-window counter."""

    def __init__(self, *, max_keys: int = 4096, window_seconds: float = 60.0) -> None:
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._window = window_seconds
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def allow(self, key: str, limit: int, *, now: float | None = None) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        ts = now if now is not None else time.monotonic()
        cutoff = ts - self._window
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = deque()
                self._buckets[key] = bucket
            else:
                self._buckets.move_to_end(key)

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(bucket[0] + self._window - ts) + 1)
                return False, retry_after

            bucket.append(ts)
            while len(self._buckets) > self._max_keys:
                self._buckets.popitem(last=False)
            return True, 0


class RateLimitMiddleware:
    """Pure ASGI middleware enforcing auth and mutation rate limits on /api/v1/*."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        auth_limit_per_minute: int = 10,
        mutation_limit_per_minute: int = 60,
        limiter: SlidingWindowLimiter | None = None,
    ) -> None:
        self.app = app
        self.auth_limit = auth_limit_per_minute
        self.mutation_limit = mutation_limit_per_minute
        self.limiter = limiter or SlidingWindowLimiter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        client = scope.get("client")
        client_ip = client[0] if client else "unknown"

        limit: int | None = None
        bucket_key: str | None = None
        if path == "/api/v1/auth/login" and method == "POST":
            limit = self.auth_limit
            bucket_key = f"auth:{client_ip}"
        elif path.startswith("/api/v1") and method in _MUTATING_METHODS:
            limit = self.mutation_limit
            bucket_key = f"mut:{client_ip}"

        if limit is not None and bucket_key is not None:
            allowed, retry_after = self.limiter.allow(bucket_key, limit)
            if not allowed:
                state = scope.get("state", {})
                req_id = state.get("request_id", "req-unknown")
                corr_id = state.get("correlation_id", req_id)
                payload = ApiErrorResponse(
                    error=ApiErrorBody(
                        code="rate_limit_exceeded",
                        message="Too many requests. Please retry later.",
                        retryable=True,
                    ),
                    meta=ApiMeta(request_id=req_id, correlation_id=corr_id),
                )
                resp = JSONResponse(
                    status_code=429,
                    content=payload.model_dump(mode="json"),
                    headers={"Retry-After": str(retry_after)},
                )
                await resp(scope, _noop_receive, send)
                return

        await self.app(scope, receive, send)
