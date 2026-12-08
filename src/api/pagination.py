"""Bounded opaque cursor pagination utilities (SPEC-008 §12.1–12.4)."""

import base64
import binascii
from collections.abc import Callable, Sequence

from fastapi import status

from src.api.errors import ApiError
from src.schemas.api import PaginationMeta


def encode_cursor(offset: int) -> str:
    """Encode an integer offset into an opaque base64url cursor."""
    raw = f"off:{offset}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> int:
    """Decode an opaque cursor or raise ApiError(400) if malformed."""
    try:
        padding = "=" * (-len(cursor) % 4)
        decoded = base64.urlsafe_b64decode(cursor + padding).decode("ascii")
        if not decoded.startswith("off:"):
            raise ValueError("Invalid cursor prefix")
        offset = int(decoded[4:])
        if offset < 0:
            raise ValueError("Negative cursor offset")
        return offset
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise ApiError(
            status.HTTP_400_BAD_REQUEST,
            "invalid_cursor",
            "The supplied pagination cursor is malformed.",
        ) from exc


def paginate_items[T](
    items: Sequence[T],
    *,
    limit: int = 20,
    cursor: str | None = None,
    sort_key: Callable[[T], object] | None = None,
    reverse: bool = False,
) -> tuple[list[T], PaginationMeta]:
    """Deterministically sort and slice a collection with opaque cursor metadata."""
    ordered = list(items)
    if sort_key is not None:
        ordered.sort(key=sort_key, reverse=reverse)
    offset = decode_cursor(cursor) if cursor else 0
    page = ordered[offset : offset + limit]
    has_more = (offset + limit) < len(ordered)
    next_cursor = encode_cursor(offset + limit) if has_more else None
    return page, PaginationMeta(limit=limit, next_cursor=next_cursor, has_more=has_more)
