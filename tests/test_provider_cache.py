from __future__ import annotations

import io
import time
import urllib.error
from pathlib import Path

import pytest

from ai_usage_meter.providers import common


def test_cached_account_reuses_a_successful_lookup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    calls = []

    def fetch():
        calls.append(1)
        return {
            "status": "ok",
            "message": "",
            "plan": "pro",
            "limits": [{"id": "included"}],
        }

    first = common.cached_account("test", "Test", "key", fetch)
    second = common.cached_account("test", "Test", "key", fetch)

    assert first == second
    assert len(calls) == 1


def test_cached_account_honors_429_and_keeps_saved_limits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    path = common.account_cache_path("test", Path("test"))
    common.write_cache(
        path,
        {
            "account": {"status": "ok", "limits": [{"id": "saved"}]},
            "fetchedAt": 0,
            "nextRequestAt": 0,
        },
        "key",
    )

    def fetch():
        raise urllib.error.HTTPError(
            "http://example.invalid", 429, "slow down", {"Retry-After": "120"}, io.BytesIO()
        )

    result = common.cached_account("test", "Test", "key", fetch)

    assert result["status"] == "error"
    assert result["limits"] == [{"id": "saved"}]
    assert "rate limited" in result["message"]
    cache = common.read_cache(path, "key")
    assert cache["retryAt"] > time.time()
