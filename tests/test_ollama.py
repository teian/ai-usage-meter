from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path

import pytest

from ai_usage_meter.providers import ollama
from ai_usage_meter.providers.common import USER_AGENT, header_retry_at


def test_included_credits_are_a_percentage() -> None:
    limits = ollama.parse_balance(
        {
            "included": {
                "balance_usd": 72.5,
                "allowance_usd": 100,
                "period": {"until": "2026-12-31T00:00:00Z"},
            },
            "purchased": {"balance_usd": 25},
        }
    )

    assert len(limits) == 1
    assert limits[0]["id"] == "included"
    assert limits[0]["usedPercent"] == pytest.approx(27.5)
    assert limits[0]["detail"] == "$27.50 of $100.00"
    assert limits[0]["resetsAt"] == "2026-12-31T00:00:00+00:00"


def test_legacy_session_and_weekly_windows() -> None:
    limits = ollama.parse_balance(
        {
            "included": {
                "session": {"remaining_percent": 75, "resets_at": "2026-10-01T07:00:00Z"},
                "weekly": {"remaining_percent": 40, "resets_at": "2026-10-05T00:00:00Z"},
            }
        }
    )

    assert [limit["id"] for limit in limits] == ["session", "weekly"]
    assert [limit["usedPercent"] for limit in limits] == [25.0, 60.0]
    assert limits[0]["detail"] == "75% remaining"
    assert limits[1]["windowMinutes"] == 10080


def test_unknown_balance_shape_has_no_limits() -> None:
    assert ollama.parse_balance({"included": {"allowance_usd": 0, "balance_usd": 0}}) == []


def test_unparseable_reset_time_is_omitted() -> None:
    limits = ollama.parse_balance(
        {"included": {"allowance_usd": 10, "balance_usd": 5, "period": {"until": "soon"}}}
    )
    assert limits[0]["resetsAt"] is None


def test_usage_totals_groups_and_buckets_are_normalized() -> None:
    usage = ollama.normalize_usage(
        {
            "range": "7d",
            "totals": {
                "request_count": 848,
                "input_tokens": 109118067,
                "cached_input_tokens": 1000,
                "output_tokens": 0,
                "usage_usd": 1.13052,
                "groups": [{"model": "qwen3-coder", "request_count": 800, "usage_usd": 1.0}],
                "remainder": {"request_count": 48, "usage_usd": 0.13},
            },
            "buckets": [{"from": "2026-11-25T00:00:00Z", "request_count": 3}],
        }
    )

    assert usage is not None
    assert usage["scope"] == "account"
    assert usage["totals"]["requests"] == 848
    # Cached input is already included in input_tokens.
    assert usage["totals"]["tokens"] == 109118067
    assert [model["model"] for model in usage["models"]] == ["qwen3-coder", "Other"]
    assert usage["daily"][0]["date"] == "2026-11-25"


def test_invalid_usage_is_ignored() -> None:
    assert ollama.normalize_usage({"totals": []}) is None


class FakeResponse:
    status = 200
    headers: dict[str, str] = {}

    def __init__(self, payload: dict) -> None:
        self._body = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args) -> bool:
        return False


def test_cloud_bearer_key_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[urllib.request.Request] = []

    def fake_urlopen(request, timeout=0):
        seen.append(request)
        return FakeResponse({"included": {"allowance_usd": 10, "balance_usd": 5}})

    monkeypatch.setattr(ollama.urllib.request, "urlopen", fake_urlopen)
    headers: dict[str, str] = {}
    limits = ollama.fetch_cloud_balance("secret-key", headers)

    assert seen[0].get_header("Authorization") == "Bearer secret-key"
    assert USER_AGENT in seen[0].headers.values()
    assert limits[0]["detail"] == "$5.00 of $10.00"


def test_local_balance_and_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    payloads = {
        "/api/balance": {"included": {"allowance_usd": 10, "balance_usd": 5}},
        "/api/me": {"plan": "pro"},
    }
    monkeypatch.setattr(
        ollama, "fetch_local_json", lambda path, **kwargs: payloads[path]
    )

    limits, plan = ollama.fetch_local_balance()

    assert plan == "pro"
    assert limits[0]["detail"] == "$5.00 of $10.00"


def test_local_rate_limit_is_not_masked(monkeypatch: pytest.MonkeyPatch) -> None:
    def rate_limited(path, **kwargs):
        raise urllib.error.HTTPError("http://x", 429, "slow down", {}, io.BytesIO())

    monkeypatch.setattr(ollama, "fetch_local_json", rate_limited)

    with pytest.raises(urllib.error.HTTPError):
        ollama.fetch_local_balance()


def test_fetch_balance_prefers_local_signin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ollama, "fetch_local_balance", lambda headers=None: ([{"id": "included"}], "pro"))
    monkeypatch.setattr(ollama, "fetch_local_usage", lambda: None)
    monkeypatch.setattr(
        ollama, "fetch_cloud_balance", lambda key, headers=None: pytest.fail("cloud used")
    )

    limits, plan, usage = ollama.fetch_balance("key")

    assert plan == "pro"
    assert usage is None


def test_fetch_balance_falls_back_to_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ollama, "fetch_local_balance", lambda headers=None: None)
    monkeypatch.setattr(ollama, "fetch_local_usage", lambda: None)
    monkeypatch.setattr(
        ollama, "fetch_cloud_balance", lambda key, headers=None: [{"id": "included"}]
    )
    monkeypatch.setattr(ollama, "fetch_cloud_usage", lambda key: None)

    limits, plan, usage = ollama.fetch_balance("key")

    assert limits == [{"id": "included"}]
    assert plan is None


def test_no_local_signin_and_no_key_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ollama, "fetch_local_balance", lambda headers=None: None)

    with pytest.raises(ollama.NoCredentials):
        ollama.fetch_balance("")


def test_api_key_precedence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    key_file = tmp_path / "key"
    key_file.write_text("file-key\n", encoding="utf-8")
    monkeypatch.setenv("OLLAMA_API_KEY", "env-key")
    monkeypatch.setenv("OLLAMA_API_KEY_FILE", str(key_file))

    assert ollama.api_key() == "env-key"

    monkeypatch.delenv("OLLAMA_API_KEY")
    assert ollama.api_key() == "file-key"

    monkeypatch.delenv("OLLAMA_API_KEY_FILE")
    monkeypatch.setattr(ollama, "kwallet_key", lambda: "wallet-key")
    assert ollama.api_key() == "wallet-key"


def test_collect_returns_the_provider_record(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        ollama,
        "account_usage",
        lambda home, skip_remote, key=None: {
            "status": "ok",
            "message": "",
            "plan": "pro",
            "limits": [{"id": "included"}],
        },
    )

    record = ollama.collect(tmp_path)

    assert record["provider"] == {
        "id": "ollama",
        "name": "Ollama Cloud",
        "icon": "applications-internet",
    }
    assert record["account"]["plan"] == "pro"
    assert record["localActivity"]["scope"] == "none"


def test_successful_balance_is_cached_for_five_minutes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    calls: list[str] = []

    def fake_fetch_balance(key, headers=None):
        calls.append(key)
        return ([{"id": "included"}], "pro", None)

    monkeypatch.setattr(ollama, "fetch_balance", fake_fetch_balance)
    home = tmp_path / "ollama-home"

    first = ollama.account_usage(home, False, key="key")
    second = ollama.account_usage(home, False, key="key")

    assert first == second
    assert len(calls) == 1


def test_retry_after_seconds_is_honored() -> None:
    now = 1_000_000.0
    assert header_retry_at({"Retry-After": "120"}, now) == now + 120


def test_429_is_not_retried_before_the_deadline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    calls = {"count": 0}

    def fake_fetch_balance(key, headers=None):
        calls["count"] += 1
        raise urllib.error.HTTPError(
            "http://x", 429, "slow down", {"Retry-After": "120"}, io.BytesIO()
        )

    monkeypatch.setattr(ollama, "fetch_balance", fake_fetch_balance)
    home = tmp_path / "ollama-home"

    first = ollama.account_usage(home, False, key="key")
    assert first["status"] == "error"
    assert calls["count"] == 1

    second = ollama.account_usage(home, False, key="key")
    assert second["status"] == "error"
    assert calls["count"] == 1  # the cooldown prevented a second request


def test_429_keeps_the_last_successful_limits(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    calls = {"count": 0}

    def fake_fetch_balance(key, headers=None):
        calls["count"] += 1
        if calls["count"] == 1:
            return ([{"id": "included", "usedPercent": 10}], "pro", None)
        raise urllib.error.HTTPError(
            "http://x", 429, "slow down", {"Retry-After": "1"}, io.BytesIO()
        )

    monkeypatch.setattr(ollama, "fetch_balance", fake_fetch_balance)
    home = tmp_path / "ollama-home"

    first = ollama.account_usage(home, False, key="key")
    assert first["status"] == "ok"

    # Bypass the cached success so the 429 path is exercised.
    cache = ollama.usage_cache_path(home)
    data = json.loads(cache.read_text())
    data["nextRequestAt"] = 0
    data["fetchedAt"] = 0
    cache.write_text(json.dumps(data))

    second = ollama.account_usage(home, False, key="key")

    assert second["status"] == "error"
    assert second["limits"] == [{"id": "included", "usedPercent": 10}]
    assert "last successful limits" in second["message"]
