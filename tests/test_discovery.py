from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from ai_usage_meter.providers import discovery
from ai_usage_meter.providers.discovery import discover_cli_logins, format_cli_logins


@pytest.fixture
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("HOME", str(tmp_path))
    for variable in (
        "CLAUDE_CONFIG_DIR",
        "CLAUDE_SECURESTORAGE_CONFIG_DIR",
        "CLAUDE_BIN",
        "CODEX_HOME",
        "CODEX_BIN",
        "OLLAMA_HOME",
        "OLLAMA_BIN",
        "OLLAMA_HOST",
        "OLLAMA_API_KEY",
        "OLLAMA_API_KEY_FILE",
        "GEMINI_CLI_HOME",
        "GEMINI_BIN",
        "GEMINI_API_KEY",
        "VIBE_HOME",
        "VIBE_BIN",
        "MISTRAL_API_KEY",
    ):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    monkeypatch.setattr(discovery, "_ollama_server_reachable", lambda timeout=1.0: False)
    return tmp_path


def _write(path: Path, data: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_claude_login_is_discovered_without_exposing_token(isolated_home: Path) -> None:
    credential = _write(
        isolated_home / ".claude/.credentials.json",
        {
            "claudeAiOauth": {
                "accessToken": "super-secret-token",
                "refreshToken": "super-secret-refresh",
                "subscriptionType": "max",
            }
        },
    )
    login = discover_cli_logins()["claude"]

    assert login.available
    assert login.auth == "oauth"
    assert login.credential == credential
    assert "max" in login.detail
    assert "super-secret" not in repr(login)


def test_claude_secure_storage_override(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    other = isolated_home / "secure-home"
    credential = _write(
        other / ".credentials.json",
        {"claudeAiOauth": {"accessToken": "token"}},
    )
    monkeypatch.setenv("CLAUDE_SECURESTORAGE_CONFIG_DIR", str(other))

    assert discover_cli_logins()["claude"].credential == credential


def test_missing_claude_login(isolated_home: Path) -> None:
    login = discover_cli_logins()["claude"]
    assert not login.available
    assert login.auth == "none"


def test_codex_login_is_discovered(isolated_home: Path) -> None:
    credential = _write(
        isolated_home / ".codex/auth.json",
        {"auth_mode": "chatgpt", "tokens": {"account_id": "acct"}},
    )
    login = discover_cli_logins()["codex"]

    assert login.available
    assert login.auth == "oauth"
    assert login.credential == credential


def test_codex_api_key_is_a_fallback(isolated_home: Path) -> None:
    _write(isolated_home / ".codex/auth.json", {"OPENAI_API_KEY": "sk-test"})
    login = discover_cli_logins()["codex"]

    assert login.available
    assert login.auth == "api_key"


def test_ollama_prefers_local_signin(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(discovery, "_ollama_server_reachable", lambda timeout=1.0: True)
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama-key")

    login = discover_cli_logins()["ollama"]

    assert login.auth == "local_server"
    assert login.credential is None


def test_ollama_api_key_fallback(isolated_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_API_KEY", "ollama-key")

    login = discover_cli_logins()["ollama"]

    assert login.auth == "api_key"


def test_format_never_prints_secrets(isolated_home: Path) -> None:
    _write(
        isolated_home / ".claude/.credentials.json",
        {"claudeAiOauth": {"accessToken": "super-secret-token"}},
    )
    _write(isolated_home / ".codex/auth.json", {"tokens": {"account_id": "acct"}})

    text = "\n".join(format_cli_logins())

    assert "super-secret" not in text
    assert "claude:" in text
    assert "codex:" in text
    assert "ollama:" in text


def test_mistral_vibe_login_is_discovered(isolated_home: Path) -> None:
    mechanism = _write(
        isolated_home / ".vibe/auth_mechanism.json", {"version": 1, "mechanism": "oidc"}
    )
    login = discover_cli_logins()["mistral"]

    assert login.auth == "oauth"
    assert login.credential == mechanism
