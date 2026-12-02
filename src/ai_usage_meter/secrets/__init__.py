"""Secret storage backends.

KWallet is the default on KDE. The file backend is a fallback only; callers
that care can inspect ``getattr(store, "encrypted", True)``.
"""

from __future__ import annotations

from .base import SecretError, SecretNotFound, SecretStore
from .file import FileStore
from .kwallet import KWalletError, KWalletStore, KWalletUnavailable

__all__ = [
    "SecretError",
    "SecretNotFound",
    "SecretStore",
    "FileStore",
    "KWalletError",
    "KWalletStore",
    "KWalletUnavailable",
    "create_secret_store",
]


async def create_secret_store(backend: str = "auto") -> SecretStore:
    """Create the requested store.

    ``auto`` prefers KWallet and falls back to the ``0600`` file store.
    ``kwallet`` fails instead of falling back.
    """
    if backend == "file":
        return FileStore()
    if backend == "kwallet":
        if not await KWalletStore.is_available():
            raise KWalletUnavailable("KWallet is not available")
        return KWalletStore()
    if backend != "auto":
        raise ValueError(f"unknown secret backend: {backend!r}")

    if await KWalletStore.is_available():
        return KWalletStore()
    return FileStore()
