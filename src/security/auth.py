"""PBKDF2-HMAC-SHA256 password hashing, bounded SessionStore, and auth dependency."""

import base64
import hashlib
import hmac
import secrets
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Request, status

from src.schemas.security import AuthUserView

_DEFAULT_ITERATIONS = 600_000


def hash_password(password: str, *, iterations: int = _DEFAULT_ITERATIONS) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a 16-byte CSPRNG salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(digest).decode("ascii")
    return f"pbkdf2_sha256${iterations}${salt_b64}${hash_b64}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a plaintext password against a PBKDF2-HMAC-SHA256 hash in constant time."""
    try:
        scheme, iter_str, salt_b64, hash_b64 = encoded_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        if iterations < 1000:
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(hash_b64.encode("ascii"))
    except (ValueError, TypeError):
        return False

    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(computed, expected)


@dataclass
class SessionRecord:
    """Server-side operator session metadata."""

    session_id: str
    username: str
    created_at: datetime
    last_accessed_at: datetime
    expires_at: datetime


class SessionStore:
    """Thread-safe bounded server-side session store with idle and absolute expiry."""

    def __init__(
        self,
        *,
        idle_timeout_seconds: int = 1800,
        absolute_lifetime_seconds: int = 43200,
        max_sessions: int = 1024,
    ) -> None:
        self._lock = threading.Lock()
        self._idle_timeout = timedelta(seconds=idle_timeout_seconds)
        self._absolute_lifetime = timedelta(seconds=absolute_lifetime_seconds)
        self._max_sessions = max_sessions
        self._sessions: OrderedDict[str, SessionRecord] = OrderedDict()

    def create_session(self, username: str, *, now: datetime | None = None) -> SessionRecord:
        """Create a new CSPRNG session (>= 128-bit entropy)."""
        ts = now or datetime.now(UTC)
        sid = secrets.token_urlsafe(32)
        record = SessionRecord(
            session_id=sid,
            username=username,
            created_at=ts,
            last_accessed_at=ts,
            expires_at=ts + self._absolute_lifetime,
        )
        with self._lock:
            self._sessions[sid] = record
            self._sessions.move_to_end(sid)
            while len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)
        return record

    def validate_session(
        self, session_id: str, *, now: datetime | None = None
    ) -> SessionRecord | None:
        """Validate session existence, idle timeout, and absolute lifetime."""
        ts = now or datetime.now(UTC)
        with self._lock:
            record = self._sessions.get(session_id)
            if record is None:
                return None
            if ts >= record.expires_at or (ts - record.last_accessed_at) >= self._idle_timeout:
                self._sessions.pop(session_id, None)
                return None
            record.last_accessed_at = ts
            self._sessions.move_to_end(session_id)
            return record

    def renew_session(
        self, session_id: str, *, now: datetime | None = None
    ) -> SessionRecord | None:
        """Rotate session ID on renewal to prevent session fixation."""
        ts = now or datetime.now(UTC)
        with self._lock:
            existing = self._sessions.get(session_id)
            if existing is None:
                return None
            if ts >= existing.expires_at or (ts - existing.last_accessed_at) >= self._idle_timeout:
                self._sessions.pop(session_id, None)
                return None
            self._sessions.pop(session_id, None)
            new_sid = secrets.token_urlsafe(32)
            rotated = SessionRecord(
                session_id=new_sid,
                username=existing.username,
                created_at=existing.created_at,
                last_accessed_at=ts,
                expires_at=existing.expires_at,
            )
            self._sessions[new_sid] = rotated
            self._sessions.move_to_end(new_sid)
            return rotated

    def invalidate_session(self, session_id: str) -> None:
        """Invalidate a single session (logout)."""
        with self._lock:
            self._sessions.pop(session_id, None)

    def invalidate_user_sessions(self, username: str) -> None:
        """Invalidate all sessions belonging to a user (password change)."""
        with self._lock:
            to_remove = [sid for sid, rec in self._sessions.items() if rec.username == username]
            for sid in to_remove:
                self._sessions.pop(sid, None)


def _extract_session_token(request: Request, cookie_name: str) -> tuple[str | None, str]:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token, "bearer"
    cookie_token = request.cookies.get(cookie_name)
    if cookie_token:
        return cookie_token, "session"
    return None, "session"


async def require_auth(request: Request) -> AuthUserView:
    """Enforce session/bearer authentication when auth_enabled or non-development mode."""
    from src.api.errors import ApiError

    cfg = request.app.state.config
    if not cfg.is_auth_required:
        return AuthUserView(username=cfg.admin_username, auth_mode="local_dev")

    token, mode = _extract_session_token(request, cfg.session_cookie_name)
    if not token:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "unauthenticated",
            "Authentication required.",
        )

    session_store: SessionStore = request.app.state.session_store
    record = session_store.validate_session(token)
    if record is None:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "session_invalid",
            "Session is invalid or expired.",
        )

    return AuthUserView(
        username=record.username,
        auth_mode="bearer" if mode == "bearer" else "session",
        session_expires_at=record.expires_at,
    )
