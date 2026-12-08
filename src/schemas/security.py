"""Security Pydantic v2 schemas for authentication and secret envelopes (SPEC-011)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class LoginRequest(BaseModel):
    """Operator login request payload (SPEC-011 §5.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid", str_strip_whitespace=True)

    username: str = Field(..., min_length=1, max_length=64)
    password: SecretStr = Field(..., min_length=1, max_length=256)


class AuthUserView(BaseModel):
    """Authenticated operator view returned by /api/v1/auth/* endpoints."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    username: str = Field(..., min_length=1, max_length=64)
    role: Literal["operator"] = Field(default="operator")
    auth_mode: Literal["session", "bearer", "local_dev"] = Field(default="session")
    session_expires_at: datetime | None = Field(default=None)


class EncryptedSecretEnvelope(BaseModel):
    """Versioned AES-256-GCM at-rest secret envelope (SPEC-011 §9.3)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key_id: str = Field(..., min_length=1, max_length=32)
    alg: Literal["AES-256-GCM"] = Field(default="AES-256-GCM")
    nonce: str = Field(..., min_length=1, max_length=64)
    ciphertext: str = Field(..., min_length=1)
