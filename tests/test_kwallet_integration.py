"""Live KWallet test. Opt in with AUM_KWALLET_TEST=1.

Writes and removes a single ``__pytest__`` entry in the production folder.
Nothing else in the wallet is touched.
"""

from __future__ import annotations

import os

import pytest

from ai_usage_meter.secrets.kwallet import KWalletStore

pytestmark = pytest.mark.skipif(
    os.environ.get("AUM_KWALLET_TEST") != "1",
    reason="set AUM_KWALLET_TEST=1 to exercise the real wallet",
)


async def test_kwallet_round_trip() -> None:
    store = KWalletStore()
    token = b'{"access_token": "test", "refresh_token": "test"}'
    try:
        await store.set("__pytest__", token)
        assert await store.get("__pytest__") == token
        assert "__pytest__" in await store.keys()
        await store.delete("__pytest__")
        assert await store.get("__pytest__") is None
    finally:
        await store.close()
