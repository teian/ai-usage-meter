from __future__ import annotations

import stat

from ai_usage_meter.secrets.file import FileStore


async def test_round_trip(tmp_path) -> None:
    store = FileStore(tmp_path / "secrets.json")
    await store.set("account:a", b"\x00\x01binary\xff")
    assert await store.get("account:a") == b"\x00\x01binary\xff"
    assert await store.keys() == ["account:a"]

    await store.delete("account:a")
    assert await store.get("account:a") is None
    assert await store.keys() == []


async def test_file_is_0600(tmp_path) -> None:
    path = tmp_path / "secrets.json"
    store = FileStore(path)
    await store.set("account:a", b"value")
    mode = stat.S_IMODE(path.stat().st_mode)
    assert mode == 0o600


async def test_missing_file_reads_empty(tmp_path) -> None:
    store = FileStore(tmp_path / "nope.json")
    assert await store.get("account:a") is None
    assert await store.keys() == []
