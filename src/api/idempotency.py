"""Bounded in-memory Idempotency-Key store (SPEC-008 §13.1–13.2)."""

import hashlib
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any

from fastapi import status

from src.api.errors import ApiError


def compute_payload_hash(payload: Any) -> str:
    """Compute canonical SHA-256 hash of a JSON-serializable payload."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class IdempotencyRecord:
    """Cached response metadata for an idempotent operation."""

    payload_hash: str
    status_code: int
    body: dict[str, Any]


class IdempotencyStore:
    """Thread-safe bounded LRU store for Idempotency-Key deduplication."""

    def __init__(self, max_entries: int = 2048) -> None:
        self._lock = threading.Lock()
        self._max_entries = max_entries
        self._records: OrderedDict[tuple[str, str, str], IdempotencyRecord] = OrderedDict()

    def lookup(
        self,
        *,
        scope: str,
        operation: str,
        key: str,
        payload_hash: str,
    ) -> IdempotencyRecord | None:
        """Return cached record for identical payload, or raise 409 on payload mismatch."""
        composite = (scope, operation, key)
        with self._lock:
            record = self._records.get(composite)
            if record is None:
                return None
            if record.payload_hash != payload_hash:
                raise ApiError(
                    status.HTTP_409_CONFLICT,
                    "idempotency_conflict",
                    "Idempotency-Key was already used with a different request payload.",
                )
            self._records.move_to_end(composite)
            return record

    def store(
        self,
        *,
        scope: str,
        operation: str,
        key: str,
        payload_hash: str,
        status_code: int,
        body: dict[str, Any],
    ) -> None:
        """Record an idempotent operation result, evicting oldest entries when bounded."""
        composite = (scope, operation, key)
        with self._lock:
            self._records[composite] = IdempotencyRecord(
                payload_hash=payload_hash,
                status_code=status_code,
                body=body,
            )
            self._records.move_to_end(composite)
            while len(self._records) > self._max_entries:
                self._records.popitem(last=False)
