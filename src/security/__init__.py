"""Security, authentication, session, and at-rest encryption modules (SPEC-011)."""

from src.security.auth import (
    SessionRecord,
    SessionStore,
    hash_password,
    require_auth,
    verify_password,
)
from src.security.crypto import SecretCipher

__all__ = [
    "SecretCipher",
    "SessionRecord",
    "SessionStore",
    "hash_password",
    "require_auth",
    "verify_password",
]
