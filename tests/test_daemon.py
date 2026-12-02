from __future__ import annotations

import json
import stat
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from ai_usage_meter import cli, daemon


@pytest.fixture
def state_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path / "state" / "ai-usage-meter"


def envelope(updated_at: datetime | None = None) -> dict:
    return {
        "schemaVersion": 1,
        "updatedAt": (updated_at or datetime.now(timezone.utc)).isoformat(),
        "availableProviders": {"ollama": True},
        "providers": [],
    }


def test_snapshot_round_trip_is_0600(state_home: Path) -> None:
    data = envelope()
    daemon.write_status(data)

    assert daemon.read_status() == data
    mode = stat.S_IMODE(daemon.status_path().stat().st_mode)
    assert mode == 0o600


def test_missing_or_invalid_snapshot_reads_none(state_home: Path) -> None:
    assert daemon.read_status() is None

    daemon.status_path().parent.mkdir(parents=True, exist_ok=True)
    daemon.status_path().write_text("not json")
    assert daemon.read_status() is None


def test_freshness() -> None:
    now = datetime.now(timezone.utc)
    assert daemon.is_fresh(envelope(now), 300)
    assert not daemon.is_fresh(envelope(now - timedelta(minutes=10)), 300)
    assert daemon.is_fresh(envelope(now - timedelta(days=1)), -1)
    assert not daemon.is_fresh(None, 300)


def test_refresh_writes_an_envelope(
    state_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def collect(*, skip_remote: bool = False) -> dict:
        return {
            "schemaVersion": 1,
            "provider": {"id": "test", "name": "Test"},
            "account": {"status": "ok", "limits": [], "plan": "pro"},
        }

    monkeypatch.setitem(daemon.PROVIDERS, "test", ("Test", collect))

    result = daemon.refresh(["test"])

    assert result["availableProviders"] == {"test": True}
    assert daemon.read_status()["providers"][0]["account"]["plan"] == "pro"


def test_provider_failure_does_not_break_the_envelope(
    state_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def collect(*, skip_remote: bool = False) -> dict:
        raise RuntimeError("boom")

    monkeypatch.setitem(daemon.PROVIDERS, "test", ("Test", collect))

    result = daemon.refresh(["test"])

    assert result["availableProviders"] == {"test": False}
    assert result["providers"][0]["account"]["status"] == "error"
    assert daemon.read_status() is not None


def test_cli_status_does_not_refresh_when_asked(
    state_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = envelope()
    daemon.write_status(data)

    assert cli.main(["status", "--json", "--no-refresh"]) == 0

    assert json.loads(capsys.readouterr().out) == data


def test_refresh_preserves_providers_it_did_not_query(
    state_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(timezone.utc).isoformat()
    daemon.write_status(
        {
            "schemaVersion": 1,
            "updatedAt": now,
            "availableProviders": {"codex": True},
            "providers": [
                {
                    "schemaVersion": 1,
                    "provider": {"id": "codex", "name": "Codex"},
                    "account": {"status": "ok", "limits": []},
                }
            ],
        }
    )

    def collect(*, skip_remote: bool = False) -> dict:
        return {
            "schemaVersion": 1,
            "provider": {"id": "test", "name": "Test"},
            "account": {"status": "ok", "limits": []},
        }

    monkeypatch.setitem(daemon.PROVIDERS, "test", ("Test", collect))

    result = daemon.refresh(["test"])

    assert [record["provider"]["id"] for record in result["providers"]] == [
        "codex",
        "test",
    ]


def test_cli_status_filters_to_requested_providers(
    state_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    daemon.write_status(
        {
            "schemaVersion": 1,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "availableProviders": {"codex": True, "ollama": True},
            "providers": [
                {
                    "provider": {"id": "codex", "name": "Codex"},
                    "account": {"status": "ok", "limits": []},
                },
                {
                    "provider": {"id": "ollama", "name": "Ollama"},
                    "account": {"status": "ok", "limits": []},
                },
            ],
        }
    )

    assert cli.main(["status", "--json", "--no-refresh", "--provider", "ollama"]) == 0

    output = json.loads(capsys.readouterr().out)
    assert [record["provider"]["id"] for record in output["providers"]] == ["ollama"]
    assert output["availableProviders"] == {"ollama": True}


def test_cli_status_does_not_refresh_a_fresh_snapshot(
    state_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data = envelope()
    daemon.write_status(data)

    def unexpected_refresh(*args, **kwargs):
        raise AssertionError("a fresh snapshot must not trigger a provider lookup")

    monkeypatch.setattr(cli, "refresh", unexpected_refresh)

    assert cli.main(["status", "--json", "--max-age", "300"]) == 0
    assert json.loads(capsys.readouterr().out) == data
