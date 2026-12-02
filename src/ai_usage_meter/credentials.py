"""Credential records for secrets the daemon must own.

The normal credential source is the provider's installed CLI; see
:mod:`ai_usage_meter.providers.discovery`. This vault is the fallback for
manual API keys and tokens a CLI cannot provide. One JSON blob per account
keeps OAuth access/refresh tokens, expiry, and provider-specific extras
together. Account metadata (name, order, settings) belongs in config, not
here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .secrets import SecretError, SecretStore

_KEY_PREFIX = "account:"
_SCHEMA = 1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class StoredCredential:
    account_id: str
    provider: str
    auth: str  # "oauth" | "api_key" | "session" | "org"
    payload: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    schema: int = _SCHEMA

    def to_bytes(self) -> bytes:
        data = {
            "schema": self.schema,
            "accountId": self.account_id,
            "provider": self.provider,
            "auth": self.auth,
            "payload": self.payload,
            "createdAt": self.created_at,
            "updatedAt": self.updated_at,
        }
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")

    @classmethod
    def from_bytes(cls, raw: bytes) -> "StoredCredential":
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SecretError(f"stored credential is corrupt: {exc}") from exc

        if not isinstance(data, dict) or data.get("schema") != _SCHEMA:
            raise SecretError("stored credential has an unsupported schema")
        try:
            return cls(
                account_id=data["accountId"],
                provider=data["provider"],
                auth=data["auth"],
                payload=data.get("payload") or {},
                created_at=data["createdAt"],
                updated_at=data["updatedAt"],
            )
        except KeyError as exc:
            raise SecretError(f"stored credential is missing {exc.args[0]!r}") from exc


def _key(account_id: str) -> str:
    return f"{_KEY_PREFIX}{account_id}"


def _account_id(key: str) -> str | None:
    return key[len(_KEY_PREFIX):] if key.startswith(_KEY_PREFIX) else None


class CredentialVault:
    """Account credentials on top of a :class:`SecretStore`."""

    def __init__(self, store: SecretStore) -> None:
        self.store = store

    async def save(self, credential: StoredCredential) -> None:
        credential.updated_at = _now()
        await self.store.set(_key(credential.account_id), credential.to_bytes())

    async def load(self, account_id: str) -> StoredCredential | None:
        raw = await self.store.get(_key(account_id))
        return StoredCredential.from_bytes(raw) if raw is not None else None

    async def delete(self, account_id: str) -> None:
        await self.store.delete(_key(account_id))

    async def account_ids(self) -> list[str]:
        ids = []
        for key in await self.store.keys():
            account_id = _account_id(key)
            if account_id is not None:
                ids.append(account_id)
        return sorted(ids)

    async def close(self) -> None:
        await self.store.close()
