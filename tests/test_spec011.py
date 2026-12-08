"""SPEC-011 v1.1 Security Architecture and Threat Model test suite (TC-S11-01 to TC-S11-10)."""

from __future__ import annotations

import json
import socket
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import yaml
from fastapi import HTTPException
from pydantic import SecretStr, ValidationError

from src.api.routes import verify_internal_token
from src.config import AppConfig, ExecutionLimits, ModelProviderType
from src.llm.client import DeterministicMockModelClient
from src.main import create_app
from src.persistence.database import DatabaseManager, SqlIntegrationStore
from src.persistence.memory import InMemoryStoreBundle
from src.persistence.models import IntegrationConfigORM
from src.providers.base import fetch_provider_json
from src.providers.registry import ProviderRegistry
from src.schemas.api import ApiErrorResponse
from src.schemas.evidence import ProviderError, ProviderType
from src.schemas.integrations import ModelProviderInput, ObservabilityProviderInput
from src.schemas.security import EncryptedSecretEnvelope
from src.security.auth import SessionStore, hash_password, verify_password
from src.security.crypto import SecretCipher
from src.url_guard import resolve_and_validate_provider_url


def _addrinfo_for(ip: str, family: int) -> list[tuple]:
    sockaddr = (ip, 3100, 0, 0) if family == socket.AF_INET6 else (ip, 3100)
    return [(family, socket.SOCK_STREAM, 6, "", sockaddr)]


@pytest.fixture
async def auth_app_client(
    store_bundle: InMemoryStoreBundle,
    mock_provider_registry: ProviderRegistry,
    mock_model: DeterministicMockModelClient,
    default_limits: ExecutionLimits,
) -> AsyncIterator[httpx.AsyncClient]:
    """AsyncClient wired to FastAPI app with auth_enabled=True and rate_limit_auth_per_minute=10."""
    cfg = AppConfig(
        limits=default_limits,
        auth_enabled=True,
        admin_username="admin",
        admin_password_hash=SecretStr(hash_password("s3cret", iterations=1000)),
        rate_limit_auth_per_minute=10,
    )
    app = create_app(
        config=cfg,
        stores=store_bundle,
        providers=mock_provider_registry,
        model=mock_model,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client,
    ):
        yield client


@pytest.mark.unit
class TestSpec011Security:
    """SPEC-011 Security Architecture & Threat Model verification (TC-S11-01 to TC-S11-10)."""

    # ------------------------------------------------------------------
    # TC-S11-01: DNS-rebinding SSRF (SEC-TH-024)
    # ------------------------------------------------------------------
    @pytest.mark.parametrize(
        ("resolved_ip", "family"),
        [
            ("169.254.169.254", socket.AF_INET),
            ("fe80::1", socket.AF_INET6),
        ],
    )
    async def test_tc_s11_01_dns_rebinding_ssrf_blocked(
        self, resolved_ip: str, family: int
    ) -> None:
        url = "http://rebind.example.com/loki/api/v1/query_range"
        with patch(
            "src.url_guard.socket.getaddrinfo", return_value=_addrinfo_for(resolved_ip, family)
        ):
            with pytest.raises(ValueError, match="Blocked link-local"):
                resolve_and_validate_provider_url(url)

            mock_client = AsyncMock(spec=httpx.AsyncClient)
            data, err = await fetch_provider_json(
                mock_client,
                ProviderType.LOKI,
                url,
                params={"query": "{app='api'}"},
                timeout_seconds=5.0,
            )

        assert data is None
        assert isinstance(err, ProviderError)
        assert err.error_code == "SSRF_BLOCKED"
        assert err.retryable is False
        mock_client.get.assert_not_called()

    # ------------------------------------------------------------------
    # TC-S11-02: Local Compose hostname allowance
    # ------------------------------------------------------------------
    def test_tc_s11_02_local_compose_hostname_allowed(self) -> None:
        with patch(
            "src.url_guard.socket.getaddrinfo",
            return_value=_addrinfo_for("10.89.0.5", socket.AF_INET),
        ):
            assert resolve_and_validate_provider_url("http://loki:3100") == "http://loki:3100"

        with patch(
            "src.url_guard.socket.getaddrinfo",
            side_effect=socket.gaierror("Name or service not known"),
        ):
            assert resolve_and_validate_provider_url("http://loki:3100") == "http://loki:3100"

    # ------------------------------------------------------------------
    # TC-S11-03: Fail-closed non-dev config & internal token
    # ------------------------------------------------------------------
    async def test_tc_s11_03_fail_closed_non_dev_config_and_internal_token(self) -> None:
        with pytest.raises(ValidationError):
            AppConfig(
                app_env="production",
                internal_token=None,
                encryption_key=SecretStr("k"),
            )

        with pytest.raises(ValidationError):
            AppConfig(
                app_env="production",
                internal_token=SecretStr("t"),
                encryption_key=None,
            )

        non_dev_missing_token_cfg = AppConfig.model_construct(
            app_env="production",
            internal_token=None,
        )
        fake_request = SimpleNamespace(
            app=SimpleNamespace(state=SimpleNamespace(config=non_dev_missing_token_cfg))
        )
        with pytest.raises(HTTPException) as exc_info:
            await verify_internal_token(fake_request, x_internal_token=None)  # type: ignore[arg-type]
        assert exc_info.value.status_code == 401

    # ------------------------------------------------------------------
    # TC-S11-04: PBKDF2 password hashing
    # ------------------------------------------------------------------
    def test_tc_s11_04_pbkdf2_password_hashing(self) -> None:
        h1 = hash_password("s3cret", iterations=1000)
        h2 = hash_password("s3cret", iterations=1000)

        assert h1.startswith("pbkdf2_sha256$1000$")
        assert h2.startswith("pbkdf2_sha256$1000$")
        assert h1 != h2  # unique CSPRNG salt per invocation
        assert verify_password("s3cret", h1) is True
        assert verify_password("wrong", h1) is False
        assert verify_password("s3cret", "invalid-format") is False

    # ------------------------------------------------------------------
    # TC-S11-05: Public auth login & generic 401
    # ------------------------------------------------------------------
    async def test_tc_s11_05_public_auth_login_and_generic_401(
        self,
        auth_app_client: httpx.AsyncClient,
    ) -> None:
        # Unauthenticated protected route returns 401
        unauth_resp = await auth_app_client.get("/api/v1/incidents")
        assert unauth_resp.status_code == 401

        # Wrong username vs wrong password produce identical 401 ApiErrorResponse
        bad_user_resp = await auth_app_client.post(
            "/api/v1/auth/login",
            json={"username": "nonexistent", "password": "s3cret"},
        )
        bad_pass_resp = await auth_app_client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong-password"},
        )
        assert bad_user_resp.status_code == 401
        assert bad_pass_resp.status_code == 401

        err_user = ApiErrorResponse.model_validate(bad_user_resp.json())
        err_pass = ApiErrorResponse.model_validate(bad_pass_resp.json())
        assert err_user.error.code == err_pass.error.code == "invalid_credentials"
        assert err_user.error.message == err_pass.error.message

        # Valid login sets HttpOnly, SameSite=Lax cookie and returns AuthUserView
        login_resp = await auth_app_client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "s3cret"},
        )
        assert login_resp.status_code == 200
        set_cookie = login_resp.headers.get("set-cookie", "")
        assert "sentinel_session=" in set_cookie
        assert "HttpOnly" in set_cookie
        assert "samesite=lax" in set_cookie.lower()

        data = login_resp.json()["data"]
        assert data["username"] == "admin"
        assert data["auth_mode"] == "session"

        session_id = login_resp.cookies.get("sentinel_session")
        assert session_id is not None

        # Cookie-authenticated request succeeds
        cookie_ok = await auth_app_client.get("/api/v1/incidents")
        assert cookie_ok.status_code == 200

        # Bearer-authenticated request succeeds without cookie
        auth_app_client.cookies.clear()
        bearer_ok = await auth_app_client.get(
            "/api/v1/incidents",
            headers={"Authorization": f"Bearer {session_id}"},
        )
        assert bearer_ok.status_code == 200

    # ------------------------------------------------------------------
    # TC-S11-06: Session expiry & rotation
    # ------------------------------------------------------------------
    def test_tc_s11_06_session_expiry_and_rotation(self) -> None:
        store = SessionStore(idle_timeout_seconds=60, absolute_lifetime_seconds=300)
        t0 = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)

        # Idle timeout rejection
        s_idle = store.create_session("admin", now=t0)
        assert store.validate_session(s_idle.session_id, now=t0 + timedelta(seconds=30)) is not None
        assert store.validate_session(s_idle.session_id, now=t0 + timedelta(seconds=90)) is None

        # Absolute lifetime rejection even with frequent activity
        s_abs = store.create_session("admin", now=t0)
        for offset in (50, 100, 150, 200, 250):
            assert (
                store.validate_session(s_abs.session_id, now=t0 + timedelta(seconds=offset))
                is not None
            )
        assert store.validate_session(s_abs.session_id, now=t0 + timedelta(seconds=300)) is None

        # Session rotation invalidates old ID
        s_rot = store.create_session("admin", now=t0)
        old_sid = s_rot.session_id
        rotated = store.renew_session(old_sid, now=t0 + timedelta(seconds=10))
        assert rotated is not None
        assert rotated.session_id != old_sid
        assert store.validate_session(old_sid, now=t0 + timedelta(seconds=11)) is None
        assert (
            store.validate_session(rotated.session_id, now=t0 + timedelta(seconds=11)) is not None
        )

    # ------------------------------------------------------------------
    # TC-S11-07: Logout invalidation
    # ------------------------------------------------------------------
    async def test_tc_s11_07_logout_invalidation(
        self,
        auth_app_client: httpx.AsyncClient,
    ) -> None:
        login_resp = await auth_app_client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "s3cret"},
        )
        assert login_resp.status_code == 200
        session_id = login_resp.cookies.get("sentinel_session")
        assert session_id is not None

        me_before = await auth_app_client.get("/api/v1/auth/me")
        assert me_before.status_code == 200

        logout_resp = await auth_app_client.post("/api/v1/auth/logout")
        assert logout_resp.status_code == 200
        assert logout_resp.json()["data"]["logged_out"] is True
        set_cookie = logout_resp.headers.get("set-cookie", "").lower()
        assert "sentinel_session=" in set_cookie
        assert "max-age=0" in set_cookie

        # Even if client replays the old session token, server-side session is gone
        me_after = await auth_app_client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {session_id}"},
        )
        assert me_after.status_code == 401

    # ------------------------------------------------------------------
    # TC-S11-08: AES-256-GCM at-rest encryption
    # ------------------------------------------------------------------
    async def test_tc_s11_08_aes_256_gcm_at_rest_encryption(self) -> None:
        db = DatabaseManager("sqlite+aiosqlite:///:memory:")
        await db.init_schema()
        try:
            cipher = SecretCipher(key_material="master-key", key_id="v1")
            store = SqlIntegrationStore(db.session_factory, cipher=cipher)

            await store.save_observability(
                ProviderType.LOKI,
                ObservabilityProviderInput(
                    enabled=True,
                    base_url="http://loki:3100",
                    auth_header="X-Scope-OrgID",
                    auth_token=SecretStr("loki-super-secret"),
                ),
            )
            await store.save_model(
                ModelProviderInput(
                    provider=ModelProviderType.OPENAI_COMPATIBLE,
                    model_name="gpt-4o-mini",
                    base_url="https://api.openai.com/v1",
                    api_key=SecretStr("sk-openai-super-secret"),
                )
            )

            # Inspect raw database payload_json to confirm no plaintext secrets
            async with db.session_factory() as session:
                obs_row = await session.get(IntegrationConfigORM, "obs:loki")
                llm_row = await session.get(IntegrationConfigORM, "llm:active")
                assert obs_row is not None
                assert llm_row is not None
                assert "loki-super-secret" not in obs_row.payload_json
                assert "sk-openai-super-secret" not in llm_row.payload_json

                obs_raw = json.loads(obs_row.payload_json)
                llm_raw = json.loads(llm_row.payload_json)
                obs_env = EncryptedSecretEnvelope.model_validate(obs_raw["auth_token"])
                llm_env = EncryptedSecretEnvelope.model_validate(llm_raw["api_key"])
                assert obs_env.alg == "AES-256-GCM"
                assert obs_env.key_id == "v1"
                assert llm_env.alg == "AES-256-GCM"
                assert llm_env.key_id == "v1"

            # Decryption round-trip returns original SecretStr values
            loaded_obs = await store.get_observability(ProviderType.LOKI)
            loaded_llm = await store.get_model()
            assert loaded_obs is not None and loaded_obs.auth_token is not None
            assert loaded_llm is not None and loaded_llm.api_key is not None
            assert loaded_obs.auth_token.get_secret_value() == "loki-super-secret"
            assert loaded_llm.api_key.get_secret_value() == "sk-openai-super-secret"
        finally:
            await db.close()

    # ------------------------------------------------------------------
    # TC-S11-09: Sliding-window rate limiter
    # ------------------------------------------------------------------
    async def test_tc_s11_09_sliding_window_rate_limiter(
        self,
        store_bundle: InMemoryStoreBundle,
        mock_provider_registry: ProviderRegistry,
        mock_model: DeterministicMockModelClient,
        default_limits: ExecutionLimits,
    ) -> None:
        cfg = AppConfig(
            limits=default_limits,
            auth_enabled=True,
            admin_username="admin",
            admin_password_hash=SecretStr(hash_password("s3cret", iterations=1000)),
            rate_limit_auth_per_minute=3,
        )
        app = create_app(
            config=cfg,
            stores=store_bundle,
            providers=mock_provider_registry,
            model=mock_model,
        )
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://test",
            ) as client,
        ):
            for _ in range(3):
                r = await client.post(
                    "/api/v1/auth/login",
                    json={"username": "admin", "password": "wrong"},
                )
                assert r.status_code == 401

            r4 = await client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "wrong"},
            )
            assert r4.status_code == 429
            assert "retry-after" in r4.headers
            err_body = ApiErrorResponse.model_validate(r4.json())
            assert err_body.error.code == "rate_limit_exceeded"
            assert err_body.error.retryable is True

    # ------------------------------------------------------------------
    # TC-S11-10: Security headers, CORS allowlist & compose.yaml bindings
    # ------------------------------------------------------------------
    async def test_tc_s11_10_security_headers_cors_and_compose_bindings(
        self,
        auth_app_client: httpx.AsyncClient,
    ) -> None:
        resp = await auth_app_client.get("/health")
        assert resp.status_code == 200
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
        assert resp.headers.get("x-frame-options") == "DENY"

        # Allowed CORS preflight
        ok_preflight = await auth_app_client.options(
            "/api/v1/incidents",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type",
            },
        )
        assert ok_preflight.status_code == 200
        assert ok_preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"

        # Unlisted method rejected
        bad_method_preflight = await auth_app_client.options(
            "/api/v1/incidents",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "TRACE",
            },
        )
        assert bad_method_preflight.status_code == 400

        # Unlisted header rejected
        bad_header_preflight = await auth_app_client.options(
            "/api/v1/incidents",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "X-Evil-Header",
            },
        )
        assert bad_header_preflight.status_code == 400


@pytest.mark.unit
def test_tc_s11_10_compose_loopback_ports() -> None:
    """TC-S11-10: compose.yaml binds app and frontend host ports strictly to 127.0.0.1."""
    compose_data = yaml.safe_load(Path("compose.yaml").read_text(encoding="utf-8"))
    assert "127.0.0.1:8000:8000" in compose_data["services"]["app"]["ports"]
    assert "127.0.0.1:3000:3000" in compose_data["services"]["frontend"]["ports"]
