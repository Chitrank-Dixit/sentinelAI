"""Public authentication and session endpoints (SPEC-011 §5.3–5.4)."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse

from src.api.errors import ApiError, build_api_meta
from src.schemas.api import ApiResponse
from src.schemas.security import AuthUserView, LoginRequest
from src.security.auth import SessionStore, require_auth, verify_password

auth_router = APIRouter(prefix="/api/v1/auth")


def _envelope(request: Request, data: object) -> dict[str, object]:
    return {"data": data, "meta": build_api_meta(request).model_dump(mode="json")}


@auth_router.post("/login", response_model=ApiResponse[AuthUserView])
async def login(payload: LoginRequest, request: Request) -> JSONResponse:
    """Authenticate operator credentials and issue an HttpOnly session cookie."""
    cfg = request.app.state.config
    if cfg.admin_password_hash is None:
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "invalid_credentials",
            "Invalid username or password.",
        )

    username_match = hmac.compare_digest(payload.username, cfg.admin_username)
    password_match = verify_password(
        payload.password.get_secret_value(),
        cfg.admin_password_hash.get_secret_value(),
    )
    if not (username_match and password_match):
        raise ApiError(
            status.HTTP_401_UNAUTHORIZED,
            "invalid_credentials",
            "Invalid username or password.",
        )

    session_store: SessionStore = request.app.state.session_store
    session = session_store.create_session(cfg.admin_username)
    user_view = AuthUserView(
        username=session.username,
        auth_mode="session",
        session_expires_at=session.expires_at,
    )
    resp = JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, user_view.model_dump(mode="json")),
    )
    resp.set_cookie(
        key=cfg.session_cookie_name,
        value=session.session_id,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="lax",
        max_age=cfg.session_absolute_lifetime_seconds,
        path="/",
    )
    return resp


@auth_router.post("/logout", response_model=ApiResponse[dict[str, bool]])
async def logout(request: Request) -> JSONResponse:
    """Invalidate the current server-side session and clear the session cookie."""
    cfg = request.app.state.config
    session_store: SessionStore = request.app.state.session_store
    token = request.cookies.get(cfg.session_cookie_name)
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip() or None
    if token:
        session_store.invalidate_session(token)

    resp = JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, {"logged_out": True}),
    )
    resp.delete_cookie(key=cfg.session_cookie_name, path="/")
    return resp


@auth_router.get("/me", response_model=ApiResponse[AuthUserView])
async def get_current_user(
    request: Request,
    user: Annotated[AuthUserView, Depends(require_auth)],
) -> JSONResponse:
    """Return the currently authenticated operator view."""
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=_envelope(request, user.model_dump(mode="json")),
    )
