"""Secret storage contract.

A store holds opaque byte blobs keyed by an account id. JSON encoding and
schema live one layer up, in :mod:`ai_usage_meter.credentials`.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable


class SecretError(Exception):
    """Base error for secret storage failures."""


class SecretNotFound(SecretError):
    """Raised by callers that require a key which does not exist."""


@runtime_checkable
class SecretStore(Protocol):
    """Async key/value store for credentials."""

    async def get(self, key: str) -> bytes | None:
        """Return the value for ``key``, or ``None`` when absent."""

    async def set(self, key: str, value: bytes) -> None:
        """Create or replace ``key`` with ``value``."""

    async def delete(self, key: str) -> None:
        """Remove ``key``. Removing a missing key is not an error."""

    async def keys(self) -> list[str]:
        """List stored keys (never values)."""

    async def close(self) -> None:
        """Release any open handle/session."""
