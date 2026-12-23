"""Small helpers shared by provider clients.

Adapted from ai-usage-widget's ``collector/common.py`` (MIT, Copyright (c)
2026 Dean Perry); see THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import random
import re
import tempfile
import time
import urllib.error
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable

from .. import __version__
from ..paths import cache_dir

USER_AGENT = (
    f"ai-usage-meter/{__version__} (+https://github.com/teian/ai-usage-meter)"
)


def integer(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):
        return 0


def empty_local_activity() -> dict[str, Any]:
    return {
        "scope": "none",
        "historyDays": 0,
        "totals": {
            "inputTokens": 0,
            "cachedInputTokens": 0,
            "cacheWriteInputTokens": 0,
            "outputTokens": 0,
            "totalTokens": 0,
            "prompts": 0,
            "sessions": 0,
        },
        "daily": [],
        "models": [],
    }


def finite_number(value: Any) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def local_date(value: Any, fallback_mtime: float) -> str:
    try:
        if isinstance(value, (int, float)):
            stamp = value / 1000 if value > 10_000_000_000 else value
            return datetime.fromtimestamp(stamp).astimezone().date().isoformat()
        if value:
            return (
                datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                .astimezone()
                .date()
                .isoformat()
            )
    except (ValueError, OverflowError, OSError):
        pass
    return datetime.fromtimestamp(fallback_mtime).astimezone().date().isoformat()


def http_timestamp(value: str) -> float | None:
    try:
        stamp = parsedate_to_datetime(value)
        return (
            stamp.replace(tzinfo=timezone.utc).timestamp()
            if stamp.tzinfo is None
            else stamp.timestamp()
        )
    except (TypeError, ValueError, OverflowError):
        return None


def duration_seconds(value: str) -> float | None:
    """OpenAI-style reset headers use durations such as 6m0s."""
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h|d)", value)
    if not parts or "".join(number + unit for number, unit in parts) != value:
        return None
    total = sum(
        float(number) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400}[unit]
        for number, unit in parts
    )
    return finite_number(total)


def header_retry_at(headers: Any, now: float) -> float:
    """Return the latest applicable HTTP retry/reset deadline, uncapped.

    ``Retry-After`` accepts seconds or an HTTP date (RFC 9110). Anthropic and
    OpenRouter use RFC 3339 reset timestamps; OpenAI uses duration resets. A
    reset is only blocking when that bucket reports no requests/tokens left.
    """
    fields = {str(key).lower(): str(value).strip() for key, value in (headers or {}).items()}
    server_now = http_timestamp(fields.get("date", ""))
    reference = server_now if server_now is not None else now
    deadlines = [now]
    retry_after = fields.get("retry-after", "")
    delay = finite_number(retry_after)
    if delay is not None and delay >= 0:
        deadlines.append(now + delay)
    else:
        stamp = http_timestamp(retry_after)
        if stamp is not None:
            deadlines.append(now + max(0, stamp - reference))
    for key, remaining_raw in fields.items():
        if not key.startswith(("anthropic-ratelimit-", "x-ratelimit-remaining-")):
            continue
        if key.startswith("anthropic-ratelimit-") and key.endswith("-remaining"):
            reset_key = key.removesuffix("-remaining") + "-reset"
            is_duration = False
        elif key.startswith("x-ratelimit-remaining-"):
            reset_key = key.replace("-remaining-", "-reset-", 1)
            is_duration = True
        else:
            continue
        remaining = finite_number(remaining_raw)
        if remaining is None or remaining > 0:
            continue
        reset = fields.get(reset_key, "")
        if is_duration:
            seconds = duration_seconds(reset)
            if seconds is not None:
                deadlines.append(now + seconds)
        else:
            try:
                stamp = datetime.fromisoformat(reset.replace("Z", "+00:00"))
                if stamp.tzinfo is not None:
                    deadlines.append(now + max(0, stamp.timestamp() - reference))
            except (ValueError, OverflowError):
                pass
    return max(deadlines)


def backoff_seconds(failures: int, minimum: float = 60) -> float:
    # Cap only our fallback backoff, never a server-provided wait time.
    return min(3600, minimum * 2 ** min(max(0, failures - 1), 6)) + random.uniform(0, 5)


def account_cache_path(provider: str, scope: Path) -> Path:
    identity = hashlib.sha256(str(scope.resolve()).encode()).hexdigest()[:16]
    return cache_dir() / f"{provider}-{identity}.json"


def read_cache(path: Path, identity: str) -> dict[str, Any]:
    try:
        cache = json.loads(path.read_text())
        if isinstance(cache, dict):
            if cache.get("tokenHash") == hashlib.sha256(identity.encode()).hexdigest():
                return cache
            # Signing in again must not bypass a server-directed request ban.
            # Do not carry account statistics across different credentials.
            return {
                "serverNotBefore": cache.get("serverNotBefore", 0),
                "nextRequestAt": cache.get("nextRequestAt", 0),
            }
    except (OSError, ValueError):
        pass
    return {}


def write_cache(path: Path, cache: dict[str, Any], identity: str) -> bool:
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(
                {**cache, "tokenHash": hashlib.sha256(identity.encode()).hexdigest()},
                handle,
                allow_nan=False,
            )
        os.replace(temporary, path)
        return True
    except (OSError, ValueError):
        return False
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@contextmanager
def cache_lock(path: Path):
    """Only one process may poll a provider at a time."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path.with_suffix(".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield lock


def clear_cooldown(provider: str) -> None:
    """Allow a lookup right after a new sign-in; server deadlines still apply."""
    path = account_cache_path(provider, Path(provider))
    try:
        with cache_lock(path):
            cache = read_cache(path, "")
            write_cache(path, {"serverNotBefore": cache.get("serverNotBefore", 0)}, "")
    except OSError:
        pass  # A running lookup holds the lock; the next refresh catches up.


def cached_account(
    provider: str,
    label: str,
    identity: str,
    fetch: Callable[[], dict[str, Any]],
    *,
    minimum_interval: float = 300,
) -> dict[str, Any]:
    """Cache one provider account lookup and respect server backoff.

    ``fetch`` returns the account object (``status``, ``message``, ``plan``,
    ``limits``, optionally ``usage``). HTTP failures are converted into a
    cooldown; a 429's ``Retry-After`` is honored exactly.
    """
    path = account_cache_path(provider, Path(provider))
    try:
        with cache_lock(path):
            cache = read_cache(path, identity)
            saved = cache.get("account") if isinstance(cache.get("account"), dict) else {}
            now = time.time()
            retry_at = max(
                finite_number(cache.get("retryAt")) or 0,
                finite_number(cache.get("serverNotBefore")) or 0,
            )
            if retry_at > now:
                return {
                    **saved,
                    "status": saved.get("status", "error"),
                    "message": cache.get("message") or f"{label} is cooling down.",
                }
            if (finite_number(cache.get("nextRequestAt")) or 0) > now:
                return saved or {
                    "status": "error",
                    "message": f"{label} lookup is cooling down.",
                    "limits": [],
                }
            # Reserve the interval before the request so an interrupted process
            # cannot make the next one repeat it immediately.
            if not write_cache(
                path, {**cache, "nextRequestAt": now + minimum_interval}, identity
            ):
                return {
                    **saved,
                    "status": "error",
                    "message": f"Cannot save {label}'s request schedule; lookup deferred.",
                    "limits": saved.get("limits", []),
                }
            try:
                result = fetch()
            except urllib.error.HTTPError as exc:
                error_code = exc.code
                server_not_before = header_retry_at(exc.headers, time.time())
                if exc.code == 429:
                    message = f"{label} is rate limited (HTTP 429). Retrying after a cooldown."
                elif exc.code in (401, 403):
                    message = f"{label} rejected the API key or login."
                else:
                    message = f"{label} lookup returned HTTP {exc.code}."
                failures = integer(cache.get("failureCount")) + 1
                retry_at = max(
                    time.time()
                    + backoff_seconds(failures, 300 if error_code == 429 else 60),
                    server_not_before,
                )
                if saved:
                    message += " Showing the last successful data."
                if error_code == 429:
                    server_not_before = max(server_not_before, retry_at)
                write_cache(
                    path,
                    {
                        "account": saved,
                        "fetchedAt": cache.get("fetchedAt", 0),
                        "nextRequestAt": max(now + minimum_interval, retry_at),
                        "retryAt": retry_at,
                        "serverNotBefore": server_not_before,
                        "failureCount": failures,
                        "message": message,
                    },
                    identity,
                )
                return {**saved, "status": "error", "message": message, "limits": saved.get("limits", [])}
            except (OSError, ValueError) as exc:
                failures = integer(cache.get("failureCount")) + 1
                retry_at = time.time() + backoff_seconds(failures, 60)
                message = f"{label} lookup failed: {exc}"
                if saved:
                    message += " Showing the last successful data."
                write_cache(
                    path,
                    {
                        "account": saved,
                        "fetchedAt": cache.get("fetchedAt", 0),
                        "nextRequestAt": retry_at,
                        "retryAt": retry_at,
                        "failureCount": failures,
                        "message": message,
                    },
                    identity,
                )
                return {**saved, "status": "error", "message": message, "limits": saved.get("limits", [])}
            # Cache success, unavailable, and provider-semantic errors alike so
            # even a misconfigured provider is not hammered.
            write_cache(
                path,
                {
                    "account": result,
                    "fetchedAt": now,
                    "nextRequestAt": now + minimum_interval,
                },
                identity,
            )
            return result
    except OSError:
        cache = read_cache(path, identity)
        saved = cache.get("account") if isinstance(cache.get("account"), dict) else {}
        return {
            **saved,
            "status": "error",
            "message": f"{label} lookup is busy; retrying on the next refresh.",
            "limits": saved.get("limits", []),
        }
