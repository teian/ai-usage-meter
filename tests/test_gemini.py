from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from ai_usage_meter.providers import gemini


def credentials(access: str = "access", refresh: str = "refresh", expiry: int = 0) -> dict:
    return {
        "access_token": access,
        "refresh_token": refresh,
        "expiry_date": expiry,
        "scope": "scope",
        "token_type": "Bearer",
    }


def test_home_honors_the_cli_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GEMINI_CLI_HOME", str(tmp_path))
    assert gemini.gemini_home() == tmp_path / ".gemini"


def test_plain_credentials_are_loaded(tmp_path: Path) -> None:
    path = tmp_path / "oauth_creds.json"
    path.write_text(json.dumps(credentials()))

    data, found, writable = gemini.load_credentials(tmp_path)

    assert data is not None
    assert data["access_token"] == "access"
    assert found == path
    assert writable is True


def test_encrypted_file_fallback_is_read(tmp_path: Path) -> None:
    pytest.importorskip("cryptography")
    import getpass
    import hashlib
    import os
    import socket

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    store = {
        "gemini-cli-oauth": {
            "main-account": json.dumps(
                {
                    "token": {
                        "accessToken": "access",
                        "refreshToken": "refresh",
                        "expiresAt": 1796224930000,
                        "tokenType": "Bearer",
                    }
                }
            )
        }
    }
    salt = f"{socket.gethostname()}-{getpass.getuser()}-gemini-cli".encode()
    key = hashlib.scrypt(
        b"gemini-cli-oauth", salt=salt, n=16384, r=8, p=1, dklen=32
    )
    iv = os.urandom(12)
    sealed = AESGCM(key).encrypt(iv, json.dumps(store).encode(), None)
    path = tmp_path / "gemini-credentials.json"
    path.write_text(f"{iv.hex()}:{sealed[-16:].hex()}:{sealed[:-16].hex()}")

    data, found, writable = gemini.load_credentials(tmp_path)

    assert data is not None
    assert data["access_token"] == "access"
    assert data["refresh_token"] == "refresh"
    assert found == path
    assert writable is False


def test_refresh_writes_the_plain_file_atomically(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "oauth_creds.json"
    data = credentials(expiry=0)
    path.write_text(json.dumps(data))
    path.chmod(0o600)
    monkeypatch.setenv("GEMINI_OAUTH_CLIENT_ID", "client-id")
    monkeypatch.setenv("GEMINI_OAUTH_CLIENT_SECRET", "client-secret")
    monkeypatch.setattr(
        gemini,
        "request_form",
        lambda url, form, **kwargs: ({"access_token": "new", "expires_in": 3600}, {}),
    )

    token = gemini.refresh_credentials(tmp_path, data, path, True)

    assert token == "new"
    saved = json.loads(path.read_text())
    assert saved["access_token"] == "new"
    assert saved["refresh_token"] == "refresh"
    assert saved["expiry_date"] > 0
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_load_project_reads_project_and_plan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        gemini,
        "request_json",
        lambda url, **kwargs: (
            {
                "cloudaicompanionProject": "project-1",
                "paidTier": {"name": "Google AI Pro"},
            },
            {},
        ),
    )

    project, plan = gemini.load_project("token")

    assert project == "project-1"
    assert plan == "Google AI Pro"


def test_quota_buckets_become_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        gemini,
        "request_json",
        lambda url, **kwargs: (
            {
                "buckets": [
                    {
                        "modelId": "gemini-2.5-pro",
                        "remainingFraction": 0.8,
                        "resetTime": "2026-12-03T00:00:00Z",
                    },
                    {
                        "modelId": "gemini-2.5-flash",
                        "remainingFraction": 0.5,
                        "tokenType": "REQUESTS",
                    },
                ]
            },
            {},
        ),
    )

    limits = gemini.fetch_quota("token", "project")

    assert [limit["label"] for limit in limits] == [
        "Gemini 2.5 Pro",
        "Gemini 2.5 Flash",
    ]
    assert limits[0]["usedPercent"] == pytest.approx(20)
    assert limits[0]["resetsAt"] is not None


def test_fetch_account_returns_quota(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "oauth_creds.json").write_text(json.dumps(credentials()))
    monkeypatch.setattr(gemini, "load_project", lambda token: ("project", "Pro"))
    monkeypatch.setattr(
        gemini, "fetch_quota", lambda token, project: [{"id": "gemini:pro"}]
    )

    account = gemini.fetch_account(tmp_path)

    assert account["status"] == "ok"
    assert account["plan"] == "Pro"
    assert account["limits"] == [{"id": "gemini:pro"}]


def test_missing_login_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    record = gemini.collect(home=tmp_path)

    assert record["account"]["status"] == "unavailable"
    assert "Sign in with the Gemini CLI" in record["account"]["message"]


def test_api_key_hint_mentions_the_limitation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "key")

    record = gemini.collect(home=tmp_path)

    assert record["account"]["status"] == "unavailable"
    assert "cannot read subscription quota" in record["account"]["message"]
