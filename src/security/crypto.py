"""Authenticated AES-256-GCM encryption for persisted provider credentials (SPEC-011 §9.3)."""

import base64
import hashlib
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.schemas.security import EncryptedSecretEnvelope


def _derive_aes256_key(raw_key: str) -> bytes:
    """Derive a deterministic 32-byte AES-256 key from key material."""
    return hashlib.sha256(raw_key.encode("utf-8")).digest()


class SecretCipher:
    """AES-256-GCM cipher with versioned key_id support for at-rest secrets."""

    def __init__(
        self,
        key_material: str,
        *,
        key_id: str = "v1",
        previous_keys: dict[str, str] | None = None,
    ) -> None:
        self._active_key_id = key_id
        self._keys: dict[str, bytes] = {key_id: _derive_aes256_key(key_material)}
        if previous_keys:
            for old_id, old_material in previous_keys.items():
                self._keys[old_id] = _derive_aes256_key(old_material)

    @property
    def active_key_id(self) -> str:
        return self._active_key_id

    def encrypt(self, plaintext: str) -> EncryptedSecretEnvelope:
        """Encrypt a secret string using AES-256-GCM and a 96-bit CSPRNG nonce."""
        nonce = secrets.token_bytes(12)
        aesgcm = AESGCM(self._keys[self._active_key_id])
        aad = self._active_key_id.encode("utf-8")
        ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), aad)
        return EncryptedSecretEnvelope(
            key_id=self._active_key_id,
            alg="AES-256-GCM",
            nonce=base64.b64encode(nonce).decode("ascii"),
            ciphertext=base64.b64encode(ct).decode("ascii"),
        )

    def decrypt(self, envelope: EncryptedSecretEnvelope) -> str:
        """Decrypt an EncryptedSecretEnvelope using its declared key_id."""
        key = self._keys.get(envelope.key_id)
        if key is None:
            raise ValueError(f"Unknown encryption key_id '{envelope.key_id}'")
        nonce = base64.b64decode(envelope.nonce.encode("ascii"))
        ct = base64.b64decode(envelope.ciphertext.encode("ascii"))
        aesgcm = AESGCM(key)
        aad = envelope.key_id.encode("utf-8")
        plaintext_bytes = aesgcm.decrypt(nonce, ct, aad)
        return plaintext_bytes.decode("utf-8")
