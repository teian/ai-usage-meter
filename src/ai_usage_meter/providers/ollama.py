"""Ollama Cloud usage: local ``ollama signin`` first, bearer key fallback.

The local server from Ollama 0.40+ signs ``/api/balance`` and ``/api/me`` with
the machine's ``ollama signin`` key, so no API key is needed. A key from
``OLLAMA_API_KEY``, ``OLLAMA_API_KEY_FILE``, or KWallet is only used when the
local server is unavailable.

This client is deliberately conservative: at most one lookup per
``MIN_REQUEST_INTERVAL``, a shared lock across processes, exact ``Retry-After``
handling, and jittered exponential backoff for everything else.

Adapted from ai-usage-widget's ``collector/ollama.py`` (MIT, Copyright (c)
2026 Dean Perry); see THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .common import (
    USER_AGENT,
    account_cache_path,
    backoff_seconds,
    cache_lock,
    finite_number,
    header_retry_at,
    read_cache,
    write_cache,
)

SCHEMA_VERSION = 1
BALANCE_ENDPOINT = "https://ollama.com/api/balance"
USAGE_ENDPOINT = "https://ollama.com/api/usage"
USAGE_RANGE = "7d"
USAGE_QUERY = f"range={USAGE_RANGE}&group_by=model"
API_KEY_ENV = "OLLAMA_API_KEY"
API_KEY_FILE_ENV = "OLLAMA_API_KEY_FILE"
KWALLET_FOLDER = "AI Usage Meter"
KWALLET_LEGACY_FOLDERS = ("ai-usage",)
KWALLET_ENTRY = "ollama-api-key"
KWALLET_SERVICES = (
    ("org.kde.kwalletd6", "/modules/kwalletd6"),
    ("org.kde.kwalletd5", "/modules/kwalletd5"),
    ("org.kde.kwalletd", "/modules/kwalletd"),
)
MIN_REQUEST_INTERVAL = 300
TOKEN_KEYS = (
    "inputTokens",
    "cachedInputTokens",
    "cacheWriteInputTokens",
    "outputTokens",
    "totalTokens",
)


def integer(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def reset_time(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except (ValueError, OverflowError):
        return None


def usd(amount: float) -> str:
    return f"${amount:,.2f}"


# -- optional KWallet fallback ---------------------------------------------


def kwallet_wallet() -> str:
    return (
        os.environ.get("AUM_KWALLET", "").strip()
        or os.environ.get("AI_USAGE_KWALLET", "").strip()
        or "kdewallet"
    )


def kwallet_query_path() -> str | None:
    for name in ("kwallet-query", "kwallet-query6", "kwallet-query5"):
        path = shutil.which(name)
        if path:
            return path
    return None


def kwallet_is_open(wallet: str) -> bool:
    """Only read KWallet when it is already unlocked.

    A background refresh must not pop an unlock dialog, so a locked or closed
    wallet is treated as having no saved key.
    """
    methods = []
    send = shutil.which("dbus-send")
    if send:
        methods.append((send, "dbus-send"))
    busctl = shutil.which("busctl")
    if busctl:
        methods.append((busctl, "busctl"))
    for executable, kind in methods:
        for service, path in KWALLET_SERVICES:
            if kind == "dbus-send":
                command = [
                    executable,
                    "--session",
                    f"--dest={service}",
                    "--type=method_call",
                    "--print-reply",
                    path,
                    "org.kde.KWallet.isOpen",
                    f"string:{wallet}",
                ]
            else:
                command = [
                    executable,
                    "--user",
                    "call",
                    service,
                    path,
                    "org.kde.KWallet",
                    "isOpen",
                    "s",
                    wallet,
                ]
            try:
                result = subprocess.run(command, capture_output=True, text=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                continue
            if result.returncode == 0:
                return "true" in result.stdout.lower()
    return False


def kwallet_key() -> str:
    query = kwallet_query_path()
    wallet = kwallet_wallet()
    if not query or not kwallet_is_open(wallet):
        return ""
    for folder in (KWALLET_FOLDER, *KWALLET_LEGACY_FOLDERS):
        try:
            result = subprocess.run(
                [query, "-r", KWALLET_ENTRY, "-f", folder, wallet],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        # kwallet-query writes localized "not found" text to stdout but exits
        # non-zero, so trust the exit status rather than the text.
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    return ""


def api_key() -> str:
    """Return the Ollama Cloud API key, if one is configured."""
    key = os.environ.get(API_KEY_ENV, "").strip()
    if key:
        return key
    configured = os.environ.get(API_KEY_FILE_ENV, "").strip()
    if configured:
        try:
            key = Path(configured).expanduser().read_text(encoding="utf-8").strip()
        except OSError:
            key = ""
        if key:
            return key
    return kwallet_key()


# -- balance and usage ------------------------------------------------------


def parse_balance(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize both the current USD allowance and legacy plan windows."""
    included = payload.get("included") if isinstance(payload.get("included"), dict) else {}
    limits: list[dict[str, Any]] = []

    allowance = finite_number(included.get("allowance_usd"))
    balance = finite_number(included.get("balance_usd"))
    if allowance is not None and balance is not None and allowance > 0:
        remaining = min(allowance, max(0.0, balance))
        used = max(0.0, allowance - remaining)
        period = included.get("period") if isinstance(included.get("period"), dict) else {}
        limits.append(
            {
                "id": "included",
                "label": "Included credits",
                "usedPercent": used / allowance * 100,
                "windowMinutes": None,
                "resetsAt": reset_time(period.get("until")),
                "detail": f"{usd(used)} of {usd(allowance)}",
            }
        )

    for key, label, window_minutes in (
        ("session", "Session", None),
        ("weekly", "Weekly", 10080),
    ):
        window = included.get(key)
        if not isinstance(window, dict):
            continue
        remaining = finite_number(window.get("remaining_percent"))
        if remaining is None:
            continue
        remaining = min(100.0, max(0.0, remaining))
        limits.append(
            {
                "id": key,
                "label": label,
                "usedPercent": 100.0 - remaining,
                "windowMinutes": window_minutes,
                "resetsAt": reset_time(window.get("resets_at")),
                "detail": f"{remaining:g}% remaining",
            }
        )
    return limits


def usage_metrics(item: dict[str, Any]) -> dict[str, Any]:
    input_tokens = integer(item.get("input_tokens"))
    output_tokens = integer(item.get("output_tokens"))
    return {
        "requests": integer(item.get("request_count")),
        "costUsd": finite_number(item.get("usage_usd")) or 0.0,
        "inputTokens": input_tokens,
        "cachedInputTokens": integer(item.get("cached_input_tokens")),
        "outputTokens": output_tokens,
        # Cached input is already included in input_tokens.
        "tokens": input_tokens + output_tokens,
    }


def normalize_usage(payload: dict[str, Any]) -> dict[str, Any] | None:
    totals = payload.get("totals")
    if not isinstance(totals, dict):
        return None
    models = []
    groups = totals.get("groups") if isinstance(totals.get("groups"), list) else []
    for group in groups:
        if not isinstance(group, dict):
            continue
        name = str(group.get("model") or "").strip()
        if name:
            models.append({"model": name, **usage_metrics(group)})
    remainder = totals.get("remainder")
    if isinstance(remainder, dict):
        metrics = usage_metrics(remainder)
        if metrics["requests"] or metrics["tokens"] or metrics["costUsd"]:
            models.append({"model": "Other", **metrics})
    daily = []
    buckets = payload.get("buckets") if isinstance(payload.get("buckets"), list) else []
    for bucket in buckets:
        if not isinstance(bucket, dict):
            continue
        date = str(bucket.get("from") or "")[:10]
        if date:
            daily.append(
                {
                    "date": date,
                    **usage_metrics(bucket),
                    "partial": bool(bucket.get("partial")),
                }
            )
    return {
        "scope": "account",
        "range": str(payload.get("range") or USAGE_RANGE),
        "from": payload.get("from"),
        "until": payload.get("until"),
        "totals": usage_metrics(totals),
        "daily": daily,
        "models": models,
    }


class NoCredentials(ValueError):
    pass


def local_base_url() -> str:
    host = os.environ.get("OLLAMA_HOST", "").strip() or "127.0.0.1:11434"
    if "://" not in host:
        host = "http://" + host
    return host.rstrip("/")


def fetch_local_json(
    path: str,
    data: bytes | None = None,
    response_headers: dict[str, str] | None = None,
    timeout: float = 5,
) -> dict[str, Any]:
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        local_base_url() + path,
        data=data,
        headers=headers,
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response_headers is not None:
            response_headers.update(dict(response.headers.items()))
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if not isinstance(payload, dict):
        raise ValueError("Ollama returned an invalid response.")
    return payload


def fetch_local_plan() -> str | None:
    try:
        payload = fetch_local_json("/api/me", data=b"{}")
    except (OSError, ValueError):
        return None
    plan = payload.get("plan")
    if isinstance(plan, str) and plan.strip():
        return plan.strip()
    return None


def fetch_local_balance(
    response_headers: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], str | None] | None:
    """Read balance through the local server, signed with the CLI's keypair.

    A 429 is kept so the caller can back off instead of immediately retrying
    another source.
    """
    try:
        payload = fetch_local_json("/api/balance", response_headers=response_headers)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise
        return None
    except (OSError, ValueError):
        return None
    if not isinstance(payload.get("included"), dict):
        return None
    return parse_balance(payload), fetch_local_plan()


def fetch_local_usage() -> dict[str, Any] | None:
    try:
        payload = fetch_local_json(f"/api/usage?{USAGE_QUERY}", timeout=8)
    except (OSError, ValueError):
        return None
    return normalize_usage(payload)


def fetch_cloud_balance(
    key: str, response_headers: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    request = urllib.request.Request(
        BALANCE_ENDPOINT,
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        if response_headers is not None:
            response_headers.update(dict(response.headers.items()))
        payload = json.loads(response.read().decode("utf-8", errors="replace"))
    if not isinstance(payload, dict):
        raise ValueError("Ollama Cloud returned an invalid balance response.")
    return parse_balance(payload)


def fetch_cloud_usage(key: str) -> dict[str, Any] | None:
    request = urllib.request.Request(
        f"{USAGE_ENDPOINT}?{USAGE_QUERY}",
        headers={
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    return normalize_usage(payload)


def fetch_balance(
    key: str, response_headers: dict[str, str] | None = None
) -> tuple[list[dict[str, Any]], str | None, dict[str, Any] | None]:
    """Prefer the local sign-in, then a configured bearer key.

    Usage history is optional: a failure there must not hide a valid balance.
    """
    local = fetch_local_balance(response_headers)
    if local is not None:
        limits, plan = local
        return limits, plan, fetch_local_usage()
    if key:
        return fetch_cloud_balance(key, response_headers), None, fetch_cloud_usage(key)
    raise NoCredentials(
        "Sign in with `ollama signin`, or add an API key in the widget settings."
    )


# -- normalized record ------------------------------------------------------


def usage_cache_path(ollama_home: Path) -> Path:
    return account_cache_path("ollama", ollama_home)


def local_activity() -> dict[str, Any]:
    # Ollama Cloud exposes account-wide spend, not per-machine transcripts.
    return {
        "scope": "none",
        "historyDays": 0,
        "totals": {**{key: 0 for key in TOKEN_KEYS}, "prompts": 0, "sessions": 0},
        "daily": [],
        "models": [],
    }


def account_usage(
    ollama_home: Path, skip_remote: bool, key: str | None = None
) -> dict[str, Any]:
    base = {"plan": None, "limits": []}
    if skip_remote:
        return {**base, "status": "skipped", "message": "Account lookup skipped."}
    key = api_key() if key is None else key
    identity = key or "local"
    try:
        with cache_lock(usage_cache_path(ollama_home)):
            return poll_account_usage(ollama_home, identity, key)
    except OSError:
        cache = read_cache(usage_cache_path(ollama_home), identity)
        saved = cache.get("account") if isinstance(cache.get("account"), dict) else {}
        return {
            **base,
            **saved,
            "status": "error",
            "message": "Ollama Cloud lookup is busy or its request cache is unavailable. Retrying on the next refresh.",
        }


def poll_account_usage(ollama_home: Path, identity: str, key: str) -> dict[str, Any]:
    base = {"plan": None, "limits": []}
    cache_path = usage_cache_path(ollama_home)
    cache = read_cache(cache_path, identity)
    saved = cache.get("account") if isinstance(cache.get("account"), dict) else {}
    now = time.time()
    if (
        max(
            finite_number(cache.get("retryAt")) or 0,
            finite_number(cache.get("serverNotBefore")) or 0,
        )
        > now
    ):
        return {
            **base,
            **saved,
            "status": "error" if cache.get("message") or not saved else "ok",
            "message": cache.get("message")
            or (
                ""
                if saved
                else "Ollama Cloud requested a cooldown before the next usage lookup."
            ),
        }
    if (finite_number(cache.get("nextRequestAt")) or 0) > now or (
        saved
        and (finite_number(cache.get("fetchedAt")) or 0) > now - MIN_REQUEST_INTERVAL
    ):
        return (
            {**base, **saved}
            if saved
            else {**base, "status": "error", "message": "Ollama Cloud usage lookup is cooling down."}
        )
    # Reserve the interval before HTTP so an interrupted process cannot cause
    # the next process to immediately repeat the request.
    if not write_cache(
        cache_path, {**cache, "nextRequestAt": now + MIN_REQUEST_INTERVAL}, identity
    ):
        return {
            **base,
            **saved,
            "status": "error",
            "message": "Cannot save Ollama Cloud's request schedule; account lookup deferred.",
        }
    error_code = None
    response_headers: dict[str, str] = {}
    server_not_before = now
    try:
        limits, plan, usage = fetch_balance(key, response_headers)
        if usage is None and isinstance(saved.get("usage"), dict):
            usage = saved["usage"]
        result = {
            **base,
            "plan": plan,
            "status": "ok" if limits else "unavailable",
            "message": ""
            if limits
            else "Ollama Cloud reported no subscription allowance for this account.",
            "limits": limits,
        }
        if usage is not None:
            result["usage"] = usage
        completed = time.time()
        server_not_before = header_retry_at(response_headers, completed)
        write_cache(
            cache_path,
            {
                "account": result,
                "fetchedAt": completed,
                "nextRequestAt": completed + MIN_REQUEST_INTERVAL,
                "serverNotBefore": server_not_before,
            },
            identity,
        )
        return result
    except urllib.error.HTTPError as exc:
        error_code = exc.code
        server_not_before = header_retry_at(exc.headers, time.time())
        if exc.code == 429:
            message = "Ollama Cloud usage is rate limited (HTTP 429). Retrying after a cooldown."
        elif exc.code in (401, 403):
            message = "Ollama Cloud rejected the API key. Create a key at ollama.com/settings/keys."
        else:
            message = f"Ollama Cloud usage lookup returned HTTP {exc.code}."
    except NoCredentials as exc:
        message = str(exc)
        if saved:
            message += " Showing the last successful limits."
        result = {
            **base,
            **saved,
            "status": "error" if saved else "unavailable",
            "message": message,
        }
        completed = time.time()
        write_cache(
            cache_path,
            {
                "account": result,
                "fetchedAt": completed,
                "nextRequestAt": completed + MIN_REQUEST_INTERVAL,
            },
            identity,
        )
        return result
    except (OSError, ValueError) as exc:
        server_not_before = header_retry_at(response_headers, time.time())
        message = f"Ollama Cloud limits unavailable: {exc}"
    latest_cache = read_cache(cache_path, identity)
    if (finite_number(latest_cache.get("fetchedAt")) or 0) > (
        finite_number(cache.get("fetchedAt")) or 0
    ):
        cache = latest_cache
        saved = cache.get("account") if isinstance(cache.get("account"), dict) else saved
    if saved:
        message += " Showing the last successful limits."
    completed = time.time()
    failures = integer(cache.get("failureCount")) + 1
    retry_at = max(
        completed + backoff_seconds(failures, 300 if error_code == 429 else 60),
        server_not_before,
    )
    # Persist throttle waits independently of credentials; a new key is not
    # permission to bypass an HTTP request-rate restriction.
    if error_code == 429:
        server_not_before = max(server_not_before, retry_at)
    write_cache(
        cache_path,
        {
            "account": saved,
            "fetchedAt": cache.get("fetchedAt", 0),
            "nextRequestAt": max(now + MIN_REQUEST_INTERVAL, retry_at),
            "retryAt": retry_at,
            "serverNotBefore": server_not_before,
            "failureCount": failures,
            "message": message,
        },
        identity,
    )
    return {**base, **saved, "status": "error", "message": message}


def collect(
    ollama_home: Path | None = None,
    skip_remote: bool = False,
    key: str | None = None,
) -> dict[str, Any]:
    """Return a normalized Ollama Cloud provider record."""
    home = ollama_home or Path(os.environ.get("OLLAMA_HOME", Path.home() / ".ollama"))
    return {
        "schemaVersion": SCHEMA_VERSION,
        "provider": {
            "id": "ollama",
            "name": "Ollama Cloud",
            "icon": "applications-internet",
        },
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "account": account_usage(home, skip_remote, key),
        "localActivity": local_activity(),
    }
