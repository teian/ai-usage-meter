from __future__ import annotations

from pathlib import Path

import pytest

from ai_usage_meter.providers import zai


def quota_payload():
    return {
        "success": True,
        "data": {
            "limits": [
                {
                    "type": "TOKENS_LIMIT",
                    "unit": 3,
                    "number": 5,
                    "percentage": 42,
                    "nextResetTime": 1796224930000,
                },
                {
                    "type": "TOKENS_LIMIT",
                    "unit": 6,
                    "number": 1,
                    "percentage": 10,
                    "nextResetTime": 1796224930000,
                },
                {
                    "type": "TIME_LIMIT",
                    "currentValue": 3,
                    "usage": 10,
                    "nextResetTime": 1796224930000,
                },
            ]
        },
    }


def test_limits_are_classified_and_normalized() -> None:
    limits = zai.parse_limits(quota_payload())

    assert [limit["id"] for limit in limits] == [
        "tokens_limit:300",
        "tokens_limit:10080",
        "web-searches",
    ]
    assert limits[0]["label"] == "Session"
    assert limits[0]["usedPercent"] == 42
    assert limits[0]["detail"] == "58% remaining"
    assert limits[1]["label"] == "Weekly"
    assert limits[2]["usedPercent"] == pytest.approx(30)
    assert limits[2]["detail"] == "3 of 10 searches"
    assert limits[0]["resetsAt"] is not None


def test_plan_name_is_read_from_the_subscription_list() -> None:
    assert (
        zai.parse_plan({"data": [{"productName": "GLM Coding Plan Pro"}]})
        == "GLM Coding Plan Pro"
    )
    assert zai.parse_plan({"data": []}) is None


def test_fetch_account_combines_quota_and_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_request(url, **kwargs):
        if url == zai.QUOTA_URL:
            return quota_payload(), {}
        if url == zai.SUBSCRIPTION_URL:
            return {"data": [{"productName": "GLM Coding Plan Pro"}]}, {}
        raise AssertionError(url)

    monkeypatch.setattr(zai, "request_json", fake_request)

    account = zai.fetch_account("key")

    assert account["status"] == "ok"
    assert account["plan"] == "GLM Coding Plan Pro"
    assert len(account["limits"]) == 3


def test_no_coding_plan_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        zai,
        "request_json",
        lambda url, **kwargs: (
            {"success": False, "msg": "No active GLM Coding Plan"},
            {},
        ),
    )

    account = zai.fetch_account("key")

    assert account["status"] == "unavailable"
    assert "GLM Coding Plan" in account["message"]


def test_rejected_key_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        zai,
        "request_json",
        lambda url, **kwargs: (
            {"success": False, "code": 401, "msg": "unauthorized"},
            {},
        ),
    )

    account = zai.fetch_account("key")

    assert account["status"] == "error"
    assert "rejected" in account["message"].lower()


def test_collect_without_a_key_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(zai, "api_key", lambda: "")

    record = zai.collect()

    assert record["account"]["status"] == "unavailable"
    assert "ZAI_API_KEY" in record["account"]["message"]
    assert record["provider"]["id"] == "zai"


def test_collect_uses_the_configured_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(zai, "api_key", lambda: "key")
    monkeypatch.setattr(
        zai,
        "fetch_account",
        lambda key: {
            "status": "ok",
            "message": "",
            "plan": "Pro",
            "limits": [{"id": "session"}],
        },
    )

    record = zai.collect()

    assert record["account"]["plan"] == "Pro"
    assert record["localActivity"]["scope"] == "none"
