from __future__ import annotations

import pytest

from ai_usage_meter.credentials import CredentialVault, StoredCredential
from ai_usage_meter.secrets import SecretError


class MemoryStore:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}

    async def get(self, key: str) -> bytes | None:
        return self.data.get(key)

    async def set(self, key: str, value: bytes) -> None:
        self.data[key] = value

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)

    async def keys(self) -> list[str]:
        return sorted(self.data)

    async def close(self) -> None:
        return None


def test_round_trip() -> None:
    credential = StoredCredential(
        account_id="claude:abc123",
        provider="claude",
        auth="oauth",
        payload={"access_token": "a", "refresh_token": "r", "expires_at": 123},
    )
    decoded = StoredCredential.from_bytes(credential.to_bytes())
    assert decoded.account_id == credential.account_id
    assert decoded.provider == "claude"
    assert decoded.auth == "oauth"
    assert decoded.payload == credential.payload


def test_rejects_unknown_schema() -> None:
    with pytest.raises(SecretError):
        StoredCredential.from_bytes(b'{"schema": 99}')


def test_rejects_corrupt_json() -> None:
    with pytest.raises(SecretError):
        StoredCredential.from_bytes(b"not json")


async def test_vault_round_trip_and_listing() -> None:
    store = MemoryStore()
    vault = CredentialVault(store)

    await vault.save(
        StoredCredential(
            account_id="codex:1",
            provider="codex",
            auth="oauth",
            payload={"access_token": "token"},
        )
    )
    await vault.save(
        StoredCredential(
            account_id="zai:2",
            provider="zai",
            auth="api_key",
            payload={"api_key": "key"},
        )
    )

    assert await vault.account_ids() == ["codex:1", "zai:2"]
    loaded = await vault.load("codex:1")
    assert loaded is not None
    assert loaded.payload == {"access_token": "token"}

    await vault.delete("codex:1")
    assert await vault.account_ids() == ["zai:2"]
    assert await vault.load("codex:1") is None
