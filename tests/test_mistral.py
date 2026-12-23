from __future__ import annotations

import urllib.error
from pathlib import Path

import pytest

from ai_usage_meter.providers import mistral


@pytest.fixture(autouse=True)
def no_vibe_sign_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Never reach the developer's own Mistral Vibe sign-in.
    monkeypatch.setenv("VIBE_HOME", str(tmp_path / "vibe"))
    monkeypatch.setattr(mistral.vibe, "resolve_app_server", lambda: None)


def budget_payload():
    return {
        "vibe_budget": {
            "usage_percentage": 40,
            "initial_budget": 100,
            "reset_at": "2026-12-03T00:00:00Z",
            "payg_enabled": False,
        },
        "api_budget": {
            "usage_percentage": 120,
            "initial_budget": 50,
            "reset_at": "2026-12-03T00:00:00Z",
            "payg_enabled": True,
        },
    }


def test_budgets_are_normalized_and_percentages_clamped() -> None:
    limits = mistral.parse_budget(budget_payload())

    assert [limit["label"] for limit in limits] == ["Vibe & Studio", "API"]
    assert limits[0]["usedPercent"] == 40
    assert limits[0]["detail"] == "40% of monthly allowance"
    assert limits[0]["resetsAt"] is not None
    assert limits[1]["usedPercent"] == 100
    assert "120% of monthly allowance" in limits[1]["detail"]
    assert "pay-as-you-go" in limits[1]["detail"]


def test_zero_initial_budget_is_ignored() -> None:
    limits = mistral.parse_budget(
        {"vibe_budget": {"usage_percentage": 10, "initial_budget": 0}}
    )
    assert limits == []


def test_plan_name_is_read() -> None:
    assert mistral.parse_plan({"plan_name": "Pro"}) == "Pro"
    assert mistral.parse_plan({}) is None


def test_fetch_account_reads_budget_and_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payloads = {
        mistral.BUDGET_URL: budget_payload(),
        mistral.SUBSCRIPTION_URL: {"plan_name": "Pro", "vibe_payg_enabled": False},
    }

    monkeypatch.setattr(
        mistral, "request_json", lambda url, **kwargs: (payloads[url], {})
    )

    account = mistral.fetch_account("key")

    assert account["status"] == "ok"
    assert account["plan"] == "Pro"
    assert [limit["label"] for limit in account["limits"]] == ["Vibe & Studio", "API"]


def test_missing_permission_keeps_the_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_request(url, **kwargs):
        if url == mistral.BUDGET_URL:
            raise urllib.error.HTTPError(url, 403, "forbidden", {}, None)
        return {"plan_name": "Team"}, {}

    monkeypatch.setattr(mistral, "request_json", fake_request)

    account = mistral.fetch_account("key")

    assert account["status"] == "error"
    assert "see_org_inference_usage" in account["message"]
    assert account["plan"] == "Team"
    assert account["limits"] == []


def test_missing_billing_route_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_request(url, **kwargs):
        if url == mistral.BUDGET_URL:
            raise urllib.error.HTTPError(url, 404, "not found", {}, None)
        return {"plan_name": "Pro"}, {}

    monkeypatch.setattr(mistral, "request_json", fake_request)

    account = mistral.fetch_account("key")

    assert account["status"] == "error"
    assert "not available" in account["message"]


def test_dotenv_key_is_used(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    (tmp_path / ".env").write_text("MISTRAL_API_KEY=dotenv-key\n", encoding="utf-8")
    monkeypatch.setattr(mistral, "kwallet_entry", lambda entry: "")

    assert mistral.api_key() == "dotenv-key"

    monkeypatch.setenv("MISTRAL_API_KEY", "env-key")
    assert mistral.api_key() == "env-key"


def test_collect_without_a_key_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mistral, "api_key", lambda: "")

    record = mistral.collect()

    assert record["account"]["status"] == "unavailable"
    assert "API key" in record["account"]["message"]
    assert record["account"]["setup"] == "settings"
    assert record["provider"]["id"] == "mistral"


def test_collect_uses_the_configured_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(mistral, "api_key", lambda: "key")
    monkeypatch.setattr(
        mistral,
        "fetch_account",
        lambda key: {
            "status": "ok",
            "message": "",
            "plan": "Pro",
            "limits": [{"id": "vibe_budget"}],
        },
    )

    record = mistral.collect()

    assert record["account"]["plan"] == "Pro"
    assert record["localActivity"]["scope"] == "none"
