from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

from ai_usage_meter import cli
from ai_usage_meter.providers import common, mistral, vibe

FAKE_SERVER = """#!{python}
import json, sys
replies = json.loads({replies!r})
ready = False
for line in sys.stdin:
    message = json.loads(line)
    method = message["method"]
    if method == "initialized":
        ready = "params" in message
        continue
    if method == "initialize":
        reply = {{"result": {{}}}}
    elif not ready:
        reply = {{"error": {{"message": "initialize must be the first request"}}}}
    else:
        queue = replies[method]
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
    print(json.dumps({{"id": message["id"], **reply}}), flush=True)
"""


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIBE_HOME", str(tmp_path / "vibe"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    monkeypatch.setattr(mistral, "kwallet_entry", lambda entry: "")
    monkeypatch.setattr(vibe, "POLL_INTERVAL", 0)


def fake_server(monkeypatch, tmp_path: Path, replies: dict) -> None:
    path = tmp_path / "vibe-app-server"
    path.write_text(
        FAKE_SERVER.format(python=sys.executable, replies=json.dumps(replies)),
        encoding="utf-8",
    )
    path.chmod(0o755)
    monkeypatch.setenv("VIBE_APP_SERVER_BIN", str(path))


def sign_in(tmp_path: Path, mechanism: str = "oidc") -> None:
    (tmp_path / "vibe").mkdir()
    (tmp_path / "vibe/auth_mechanism.json").write_text(
        json.dumps({"version": 1, "mechanism": mechanism}), encoding="utf-8"
    )


def test_signed_in_only_for_an_oauth_sign_in(tmp_path: Path) -> None:
    assert not vibe.signed_in()
    sign_in(tmp_path, "api_key")
    assert not vibe.signed_in()
    (tmp_path / "vibe/auth_mechanism.json").write_text('{"mechanism": "oidc"}')
    assert vibe.signed_in()


def test_account_is_read_with_the_vibe_sign_in(monkeypatch, tmp_path: Path) -> None:
    sign_in(tmp_path)
    fake_server(
        monkeypatch,
        tmp_path,
        {"setup/oidc-headers": [{"result": {"headers": {"Authorization": "Bearer t"}}}]},
    )
    seen = []

    def request(url, headers):
        seen.append(headers)
        if url == mistral.BUDGET_URL:
            return {"vibe_budget": {"usage_percentage": 40, "initial_budget": 1}}, {}
        return {"plan_name": "Pro"}, {}

    monkeypatch.setattr(mistral, "request_json", request)

    account = mistral.collect()["account"]

    assert account["status"] == "ok"
    assert account["plan"] == "Pro"
    assert seen == [{"Authorization": "Bearer t"}] * 2
    cached = "".join(p.read_text() for p in (tmp_path / "cache").rglob("*.json"))
    assert "Bearer" not in cached


EXPIRED = {
    "setup/oidc-headers": [
        {"error": {"message": "OIDC re-login required: refresh token rejected"}}
    ]
}


def test_expired_sign_in_asks_for_a_new_one(monkeypatch, tmp_path: Path) -> None:
    sign_in(tmp_path)
    fake_server(monkeypatch, tmp_path, EXPIRED)

    account = mistral.collect()["account"]

    assert account["status"] == "unavailable"
    assert account["setup"] == "login"
    assert "expired" in account["message"]


def test_expired_sign_in_falls_back_to_an_api_key(monkeypatch, tmp_path: Path) -> None:
    sign_in(tmp_path)
    fake_server(monkeypatch, tmp_path, EXPIRED)
    monkeypatch.setenv("MISTRAL_API_KEY", "key")
    monkeypatch.setattr(mistral, "fetch_account", lambda key: {"status": "ok", "key": key})

    assert mistral.collect()["account"] == {"status": "ok", "key": "key"}


def test_temporary_failure_does_not_ask_for_a_sign_in(monkeypatch, tmp_path: Path) -> None:
    sign_in(tmp_path)
    fake_server(
        monkeypatch,
        tmp_path,
        {
            "setup/oidc-headers": [
                {"error": {"message": "changed during refresh; retry or re-login"}}
            ]
        },
    )

    account = mistral.collect()["account"]

    assert account["status"] == "error"
    assert "setup" not in account


def test_setup_action_depends_on_the_installed_cli(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(vibe, "resolve_app_server", lambda: "/bin/vibe-app-server")
    assert mistral.collect()["account"]["setup"] == "login"
    monkeypatch.setattr(vibe, "resolve_app_server", lambda: None)
    assert mistral.collect()["account"]["setup"] == "settings"


def test_login_opens_the_browser_once_and_waits(monkeypatch, tmp_path: Path) -> None:
    url = "https://auth.example.test/authorize"
    waiting = {"result": {"status": "waiting", "authorizationUrl": url}}
    fake_server(
        monkeypatch,
        tmp_path,
        {
            "setup/oidc-start": [{"result": {"attemptId": "a"}}],
            "setup/oidc-poll": [
                {"result": {"status": "waiting"}},
                waiting,
                waiting,
                {"result": {"status": "completed"}},
            ],
        },
    )
    opened: list[str] = []

    vibe.login(notify=lambda text: None, open_url=opened.append)

    assert opened == [url]


def test_login_reports_a_failure(monkeypatch, tmp_path: Path) -> None:
    fake_server(
        monkeypatch,
        tmp_path,
        {
            "setup/oidc-start": [{"result": {"attemptId": "a"}}],
            "setup/oidc-poll": [{"result": {"status": "failed", "detail": "Denied."}}],
        },
    )

    with pytest.raises(vibe.VibeError, match="Denied."):
        vibe.login(notify=lambda text: None, open_url=lambda url: None)


def test_login_command_lifts_only_the_local_cooldown(monkeypatch, tmp_path: Path) -> None:
    path = common.account_cache_path("mistral", Path("mistral"))
    blocked = time.time() + 900
    common.write_cache(
        path,
        {"nextRequestAt": blocked, "retryAt": blocked, "serverNotBefore": blocked},
        mistral.LOGIN_IDENTITY,
    )
    monkeypatch.setattr(vibe, "login", lambda: None)

    assert cli.main(["login", "mistral"]) == 0

    cache = common.read_cache(path, mistral.LOGIN_IDENTITY)
    assert not cache["nextRequestAt"]
    assert cache["serverNotBefore"] == blocked


def test_login_command_reports_an_error(monkeypatch, capsys) -> None:
    def fail() -> None:
        raise vibe.VibeError("Denied.")

    monkeypatch.setattr(vibe, "login", fail)

    assert cli.main(["login", "mistral"]) == 1
    assert "Denied." in capsys.readouterr().err
