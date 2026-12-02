from __future__ import annotations

import urllib.error
from pathlib import Path

import pytest

from ai_usage_meter.providers import openrouter


def key_payload(**overrides):
    data = {
        "is_free_tier": False,
        "is_management_key": False,
        "limit": 100,
        "limit_remaining": 80,
        "limit_reset": "monthly",
        "effective_budget": {
            "limit_usd": 50,
            "spend_usd": 10,
            "reset_interval": "weekly",
        },
        "free_model_daily_requests": {"limit": 50, "used": 5},
    }
    data.update(overrides)
    return {"data": data}


def test_key_limits_are_normalized() -> None:
    parsed = openrouter.parse_key(key_payload())

    assert parsed["plan"] == "Pay-as-you-go"
    assert [limit["id"] for limit in parsed["limits"]] == [
        "key-limit",
        "budget",
        "free-requests",
    ]
    assert parsed["limits"][0]["usedPercent"] == pytest.approx(20)
    assert parsed["limits"][0]["detail"] == "$20.00 of $100.00"
    assert parsed["limits"][0]["resetsAt"] is not None
    assert parsed["limits"][2]["detail"] == "5 of 50 requests"


def test_credits_are_a_percentage() -> None:
    limit = openrouter.parse_credits(
        {"data": {"total_credits": 100, "total_usage": 25}}
    )

    assert limit is not None
    assert limit["id"] == "credits"
    assert limit["usedPercent"] == pytest.approx(25)
    assert limit["detail"] == "$25.00 of $100.00"


def test_activity_is_normalized_by_day_and_model() -> None:
    usage = openrouter.parse_activity(
        {
            "data": [
                {
                    "date": "2026-12-01 12:00:00",
                    "model": "openai/gpt-4o",
                    "usage": 0.5,
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "cached_tokens": 20,
                    "reasoning_tokens": 5,
                },
                {
                    "date": "2026-12-01 13:00:00",
                    "model": "openai/gpt-4o",
                    "usage": 0.25,
                    "prompt_tokens": 50,
                    "completion_tokens": 25,
                },
                {
                    "date": "2026-12-02",
                    "model": "anthropic/claude",
                    "usage": 0.1,
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                },
            ]
        }
    )

    assert usage is not None
    assert usage["scope"] == "account"
    assert usage["totals"]["costUsd"] == pytest.approx(0.85)
    assert usage["totals"]["tokens"] == 240
    assert [day["date"] for day in usage["daily"]] == ["2026-12-01", "2026-12-02"]
    assert usage["models"][0]["model"] == "openai/gpt-4o"
    assert usage["models"][0]["inputTokens"] == 130
    assert usage["models"][0]["outputTokens"] == 70


def test_fetch_account_combines_key_credits_and_activity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payloads = {
        openrouter.KEY_URL: key_payload(),
        openrouter.CREDITS_URL: {
            "data": {"total_credits": 100, "total_usage": 25}
        },
        openrouter.ACTIVITY_URL: {
            "data": [{"date": "2026-12-01", "model": "m", "usage": 1.0}]
        },
    }

    def fake_request(url, **kwargs):
        return payloads[url], {}

    monkeypatch.setattr(openrouter, "request_json", fake_request)

    account = openrouter.fetch_account("key")

    assert account["status"] == "ok"
    assert [limit["id"] for limit in account["limits"]][0] == "credits"
    assert account["usage"]["totals"]["costUsd"] == pytest.approx(1.0)


def test_fetch_account_tolerates_a_scoped_management_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payloads = {
        openrouter.KEY_URL: key_payload(is_management_key=True),
        openrouter.ACTIVITY_URL: {"data": []},
    }

    def fake_request(url, **kwargs):
        if url == openrouter.CREDITS_URL:
            raise urllib.error.HTTPError(url, 403, "forbidden", {}, None)
        return payloads[url], {}

    monkeypatch.setattr(openrouter, "request_json", fake_request)

    account = openrouter.fetch_account("key")

    assert account["status"] == "ok"
    assert all(limit["id"] != "credits" for limit in account["limits"])


def test_collect_without_a_key_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(openrouter, "api_key", lambda: "")
    record = openrouter.collect()

    assert record["account"]["status"] == "unavailable"
    assert "OPENROUTER_API_KEY" in record["account"]["message"]
    assert record["provider"]["id"] == "openrouter"


def test_collect_uses_the_configured_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(openrouter, "api_key", lambda: "key")
    monkeypatch.setattr(
        openrouter,
        "fetch_account",
        lambda key: {
            "status": "ok",
            "message": "",
            "plan": "Free",
            "limits": [{"id": "credits"}],
        },
    )

    record = openrouter.collect()

    assert record["account"]["plan"] == "Free"
    assert record["localActivity"]["scope"] == "none"
