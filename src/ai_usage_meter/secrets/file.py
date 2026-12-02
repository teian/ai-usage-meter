"""Last-resort file secret store.

This exists for systems with no KWallet/Secret Service. It is *not* encrypted:
the file is ``0600`` and lives in the user's state directory, and the backend
reports that through :attr:`FileStore.encrypted`. The KDE default is KWallet.

Values are base64-encoded so arbitrary bytes survive a JSON round trip.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import tempfile
from pathlib import Path

from ..paths import state_dir
from .base import SecretError, SecretStore

_SCHEMA = 1


class FileStore(SecretStore):
    encrypted = False

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (state_dir() / "secrets.json")
        self._lock = asyncio.Lock()

    def _load(self) -> dict[str, str]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise SecretError(f"{self.path} is not valid JSON: {exc}") from exc
        secrets = data.get("secrets", {})
        if not isinstance(secrets, dict):
            raise SecretError(f"{self.path} has an invalid 'secrets' object")
        return secrets

    def _store(self, secrets: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"schema": _SCHEMA, "secrets": secrets}, indent=2, sort_keys=True
        ).encode("utf-8")

        fd, tmp_name = tempfile.mkstemp(
            prefix=".secrets-", dir=self.path.parent
        )
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, self.path)
            os.chmod(self.path, 0o600)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
            raise

    async def get(self, key: str) -> bytes | None:
        async with self._lock:
            encoded = self._load().get(key)
        return base64.b64decode(encoded) if encoded is not None else None

    async def set(self, key: str, value: bytes) -> None:
        if not isinstance(value, (bytes, bytearray)):
            raise TypeError("file store values must be bytes")
        async with self._lock:
            secrets = self._load()
            secrets[key] = base64.b64encode(bytes(value)).decode("ascii")
            self._store(secrets)

    async def delete(self, key: str) -> None:
        async with self._lock:
            secrets = self._load()
            if key in secrets:
                del secrets[key]
                self._store(secrets)

    async def keys(self) -> list[str]:
        async with self._lock:
            return sorted(self._load())

    async def close(self) -> None:
        return None
