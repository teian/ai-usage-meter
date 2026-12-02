"""Gemini CLI subscription quota from Google Code Assist.

Credentials come from the Gemini CLI's own Google login. The legacy plain
``oauth_creds.json`` is read and refreshed in place. The CLI's newer encrypted
file fallback is read when the optional ``cryptography`` package is available;
its refreshed token is used in memory only. ``GEMINI_API_KEY`` cannot read
subscription quota, so it is only reported as a missing-login hint.
"""

from __future__ import annotations

import fcntl
import getpass
import json
import os
import socket
import tempfile
import time
import urllib.error
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .common import cached_account, empty_local_activity, finite_number
from .http import request_form, request_json

SCHEMA_VERSION = 1
PROVIDER_ID = "gemini"
NAME = "Gemini"
ICON = "applications-internet"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CODE_ASSIST_URL = "https://cloudcode-pa.googleapis.com"
LOAD_PATH = "/v1internal:loadCodeAssist"
QUOTA_PATH = "/v1internal:retrieveUserQuota"
# The Gemini CLI owns its OAuth client credentials. If its access token has
# expired, run `gemini` once; it refreshes the same credential file. Advanced
# setups can enable in-widget refresh with these two environment variables
# (the values are embedded in the Gemini CLI).
OAUTH_CLIENT_ID_ENV = "GEMINI_OAUTH_CLIENT_ID"
OAUTH_CLIENT_SECRET_ENV = "GEMINI_OAUTH_CLIENT_SECRET"
CREDENTIALS_FILE = "oauth_creds.json"
ENCRYPTED_FILE = "gemini-credentials.json"


def gemini_home() -> Path:
    base = os.environ.get("GEMINI_CLI_HOME", "").strip()
    return (Path(base) if base else Path.home()) / ".gemini"


def _expiry_ms(data: dict[str, Any]) -> int:
    value = finite_number(data.get("expiry_date"))
    if value is None:
        return 0
    return int(value * 1000) if value < 10_000_000_000 else int(value)


def _expired(data: dict[str, Any]) -> bool:
    expiry = _expiry_ms(data)
    return bool(expiry) and expiry <= time.time() * 1000 + 60_000


def _decrypt_credentials(path: Path) -> dict[str, Any] | None:
    try:
        import hashlib

        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        return None
    try:
        parts = path.read_text(encoding="utf-8").strip().split(":")
        if len(parts) != 3:
            return None
        iv = bytes.fromhex(parts[0])
        tag = bytes.fromhex(parts[1])
        ciphertext = bytes.fromhex(parts[2])
        salt = f"{socket.gethostname()}-{getpass.getuser()}-gemini-cli".encode()
        key = hashlib.scrypt(
            b"gemini-cli-oauth", salt=salt, n=16384, r=8, p=1, dklen=32
        )
        plaintext = AESGCM(key).decrypt(iv, ciphertext + tag, None)
        store = json.loads(plaintext.decode("utf-8"))
        account = store["gemini-cli-oauth"]["main-account"]
        credential = json.loads(account)
        token = credential.get("token") or {}
    except Exception:  # decryption failures are simply "not available here"
        return None
    return {
        "access_token": token.get("accessToken"),
        "refresh_token": token.get("refreshToken"),
        "token_type": token.get("tokenType"),
        "scope": token.get("scope"),
        "expiry_date": token.get("expiresAt"),
    }


def load_credentials(home: Path) -> tuple[dict[str, Any] | None, Path | None, bool]:
    """Return ``(credentials, path, writable)`` for the CLI's login."""
    plain = home / CREDENTIALS_FILE
    try:
        data = json.loads(plain.read_text(encoding="utf-8"))
        if isinstance(data, dict) and (
            data.get("access_token") or data.get("refresh_token")
        ):
            return data, plain, True
    except (OSError, ValueError):
        pass

    encrypted = home / ENCRYPTED_FILE
    data = _decrypt_credentials(encrypted)
    if data is not None and (data.get("access_token") or data.get("refresh_token")):
        return data, encrypted, False
    return None, None, False


@contextmanager
def _credential_lock(home: Path):
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = home / ".ai-usage-meter.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Gemini credential refresh is already in progress.") from exc
        yield lock


def _write_credentials(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        fd, name = tempfile.mkstemp(prefix=".oauth_creds-", dir=path.parent)
        temporary = Path(name)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _token_request(refresh_token: str) -> dict[str, Any]:
    client_id = os.environ.get(OAUTH_CLIENT_ID_ENV, "").strip()
    client_secret = os.environ.get(OAUTH_CLIENT_SECRET_ENV, "").strip()
    if not client_id or not client_secret:
        raise ValueError(
            "Gemini's access token expired. Run `gemini` once to refresh its "
            "login, or set GEMINI_OAUTH_CLIENT_ID and GEMINI_OAUTH_CLIENT_SECRET."
        )
    result, _ = request_form(
        TOKEN_URL,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    if not isinstance(result.get("access_token"), str) or not result["access_token"]:
        raise ValueError("Gemini returned an invalid credential refresh response.")
    return result


def refresh_credentials(
    home: Path,
    data: dict[str, Any],
    path: Path | None,
    writable: bool,
) -> str:
    refresh = data.get("refresh_token")
    if not refresh:
        raise ValueError("Gemini's login cannot be refreshed. Run `gemini` and sign in again.")

    if not writable or path is None:
        # Encrypted/keychain storage: use the token for this request only.
        return str(_token_request(refresh)["access_token"])

    with _credential_lock(home):
        latest, _, _ = load_credentials(home)
        latest = latest or data
        if latest.get("access_token") != data.get("access_token"):
            return str(latest.get("access_token") or "")
        result = _token_request(refresh)
        updated = dict(latest)
        updated["access_token"] = result["access_token"]
        expires = finite_number(result.get("expires_in")) or 3600
        updated["expiry_date"] = int(time.time() * 1000 + expires * 1000)
        if isinstance(result.get("refresh_token"), str) and result["refresh_token"]:
            updated["refresh_token"] = result["refresh_token"]
        if isinstance(result.get("scope"), str) and result["scope"]:
            updated["scope"] = result["scope"]
        if isinstance(result.get("token_type"), str) and result["token_type"]:
            updated["token_type"] = result["token_type"]
        _write_credentials(path, updated)
        return str(result["access_token"])


def _access_token(home: Path) -> str:
    data, path, writable = load_credentials(home)
    if not data:
        raise ValueError("Gemini CLI login not found.")
    access = data.get("access_token")
    if access and not _expired(data):
        return str(access)
    return refresh_credentials(home, data, path, writable)


def _iso(value: Any) -> str | None:
    number = finite_number(value)
    if number is not None:
        try:
            seconds = number / 1000 if number > 10_000_000_000 else number
            return datetime.fromtimestamp(seconds, timezone.utc).isoformat()
        except (ValueError, OverflowError, OSError):
            return None
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except ValueError:
        return None


def _model_label(model_id: str) -> str:
    words = []
    for part in model_id.split("-"):
        if part.lower() == "gemini":
            words.append("Gemini")
        elif part.lower() in {"pro", "flash", "lite", "ultra", "preview", "exp"}:
            words.append(part.capitalize())
        else:
            words.append(part)
    return " ".join(words) or model_id


def load_project(access_token: str) -> tuple[str | None, str | None]:
    payload, _ = request_json(
        CODE_ASSIST_URL + LOAD_PATH,
        method="POST",
        headers={"Authorization": f"Bearer {access_token}"},
        body={
            "metadata": {
                "ideType": "IDE_UNSPECIFIED",
                "platform": "PLATFORM_UNSPECIFIED",
                "pluginType": "GEMINI",
            }
        },
        timeout=15,
    )
    project = payload.get("cloudaicompanionProject")
    if isinstance(project, dict):
        project = project.get("id") or project.get("projectId")
    project = str(project).strip() if project else None

    plan = None
    for key in ("paidTier", "currentTier"):
        tier = payload.get(key)
        if isinstance(tier, dict):
            name = tier.get("name") or tier.get("id")
            if isinstance(name, str) and name.strip():
                plan = name.strip()
                break
    return project or None, plan


def fetch_quota(access_token: str, project: str) -> list[dict[str, Any]]:
    payload, _ = request_json(
        CODE_ASSIST_URL + QUOTA_PATH,
        method="POST",
        headers={"Authorization": f"Bearer {access_token}"},
        body={"project": project},
        timeout=15,
    )
    buckets = payload.get("buckets")
    if not isinstance(buckets, list):
        return []
    limits: list[dict[str, Any]] = []
    for bucket in buckets:
        if not isinstance(bucket, dict):
            continue
        model = str(bucket.get("modelId") or "").strip()
        fraction = finite_number(bucket.get("remainingFraction"))
        if not model or fraction is None:
            continue
        fraction = min(1.0, max(0.0, fraction))
        token_type = str(bucket.get("tokenType") or "").strip()
        label = _model_label(model)
        if token_type and token_type.upper() != "REQUESTS":
            label = f"{label} · {token_type.title()}"
        limits.append(
            {
                "id": f"gemini:{model}:{token_type.lower() or 'default'}",
                "label": label,
                "usedPercent": (1.0 - fraction) * 100,
                "windowMinutes": None,
                "resetsAt": _iso(bucket.get("resetTime")),
                "detail": f"{fraction * 100:g}% remaining",
            }
        )
    return limits


def fetch_account(home: Path) -> dict[str, Any]:
    data, path, writable = load_credentials(home)
    if not data:
        return {
            "status": "unavailable",
            "message": "Sign in with the Gemini CLI to see subscription quota.",
            "plan": None,
            "limits": [],
        }
    access = data.get("access_token")
    if not access or _expired(data):
        access = refresh_credentials(home, data, path, writable)

    for attempt in range(2):
        try:
            project, plan = load_project(access)
            if not project:
                return {
                    "status": "unavailable",
                    "message": "Gemini is signed in, but no Code Assist project was found. Run `gemini` once.",
                    "plan": plan,
                    "limits": [],
                }
            limits = fetch_quota(access, project)
            return {
                "status": "ok" if limits else "unavailable",
                "message": "" if limits else "Gemini returned no quota buckets.",
                "plan": plan,
                "limits": limits,
            }
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and attempt == 0 and data.get("refresh_token"):
                access = refresh_credentials(home, data, path, writable)
                continue
            raise
    raise ValueError("Gemini quota lookup failed.")


def collect(
    skip_remote: bool = False,
    home: Path | None = None,
) -> dict[str, Any]:
    home = home or gemini_home()
    if skip_remote:
        account = {
            "status": "skipped",
            "message": "Account lookup skipped.",
            "plan": None,
            "limits": [],
        }
    else:
        data, _, _ = load_credentials(home)
        if not data:
            if os.environ.get("GEMINI_API_KEY", "").strip():
                message = (
                    "Gemini API keys cannot read subscription quota. "
                    "Sign in with the Gemini CLI (`gemini`)."
                )
            else:
                message = "Sign in with the Gemini CLI (`gemini`) to see subscription quota."
            account = {
                "status": "unavailable",
                "message": message,
                "plan": None,
                "limits": [],
            }
        else:
            identity = str(
                data.get("refresh_token")
                or data.get("access_token")
                or "gemini"
            )
            account = cached_account(
                PROVIDER_ID, NAME, identity, lambda: fetch_account(home)
            )
    return {
        "schemaVersion": SCHEMA_VERSION,
        "provider": {"id": PROVIDER_ID, "name": NAME, "icon": ICON},
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "account": account,
        "localActivity": empty_local_activity(),
    }
