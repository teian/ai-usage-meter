"""OpenRouter credits, key limits, and 30-day activity.

OpenRouter has no CLI login to reuse, so the key comes from
``OPENROUTER_API_KEY``, ``OPENROUTER_API_KEY_FILE``, or KWallet. A management
key can read the whole account; a standard key shows its own spend and limits.
"""

from __future__ import annotations

import urllib.error
from datetime import datetime, timedelta, timezone
from typing import Any

from .common import cached_account, empty_local_activity, finite_number, integer
from .http import request_json
from .keys import configured_key

SCHEMA_VERSION = 1
PROVIDER_ID = "openrouter"
NAME = "OpenRouter"
ICON = "applications-internet"
KEY_URL = "https://openrouter.ai/api/v1/key"
CREDITS_URL = "https://openrouter.ai/api/v1/credits"
ACTIVITY_URL = "https://openrouter.ai/api/v1/activity"


def api_key() -> str:
    return configured_key(
        ("OPENROUTER_API_KEY",),
        "OPENROUTER_API_KEY_FILE",
        "openrouter-api-key",
    )


def _data(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def _percent(used: float, limit: float) -> float:
    if limit <= 0:
        return 0.0
    return min(100.0, max(0.0, used / limit * 100))


def _reset_at(period: str | None) -> str | None:
    """OpenRouter resets at midnight UTC; weeks start on Monday."""
    now = datetime.now(timezone.utc)
    if period == "daily":
        end = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "weekly":
        days = 7 - now.weekday()
        end = (now + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0)
    elif period == "monthly":
        year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
        end = datetime(year, month, 1, tzinfo=timezone.utc)
    else:
        return None
    return end.isoformat()


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _limit(identifier: str, label: str, used: float, limit: float, detail: str,
           resets_at: str | None = None, window_minutes: int | None = None) -> dict[str, Any]:
    return {
        "id": identifier,
        "label": label,
        "usedPercent": _percent(used, limit),
        "windowMinutes": window_minutes,
        "resetsAt": resets_at,
        "detail": detail,
    }


def parse_key(payload: dict[str, Any]) -> dict[str, Any]:
    data = _data(payload)
    limits: list[dict[str, Any]] = []

    limit = finite_number(data.get("limit"))
    remaining = finite_number(data.get("limit_remaining"))
    if limit is not None and limit > 0 and remaining is not None:
        used = max(0.0, limit - max(0.0, remaining))
        limits.append(
            _limit(
                "key-limit",
                "Key Limit",
                used,
                limit,
                f"{_money(used)} of {_money(limit)}",
                _reset_at(str(data.get("limit_reset") or "")),
            )
        )

    budget = data.get("effective_budget")
    if isinstance(budget, dict):
        budget_limit = finite_number(budget.get("limit_usd"))
        budget_spend = finite_number(budget.get("spend_usd"))
        if budget_limit is not None and budget_limit > 0 and budget_spend is not None:
            used = max(0.0, budget_spend)
            limits.append(
                _limit(
                    "budget",
                    "Budget",
                    used,
                    budget_limit,
                    f"{_money(used)} of {_money(budget_limit)}",
                    _reset_at(str(budget.get("reset_interval") or "")),
                )
            )

    free = data.get("free_model_daily_requests")
    if isinstance(free, dict):
        free_limit = finite_number(free.get("limit"))
        free_used = finite_number(free.get("used"))
        if free_limit is not None and free_limit > 0 and free_used is not None:
            used = max(0.0, free_used)
            limits.append(
                _limit(
                    "free-requests",
                    "Free Requests",
                    used,
                    free_limit,
                    f"{used:g} of {free_limit:g} requests",
                    _reset_at("daily"),
                )
            )

    if data.get("is_free_tier"):
        plan = "Free"
    elif data.get("is_management_key"):
        plan = "Management"
    else:
        plan = "Pay-as-you-go"
    return {"plan": plan, "limits": limits}


def parse_credits(payload: dict[str, Any]) -> dict[str, Any] | None:
    data = _data(payload)
    total = finite_number(data.get("total_credits"))
    usage = finite_number(data.get("total_usage"))
    if total is None or usage is None or total <= 0:
        return None
    used = min(total, max(0.0, usage))
    return _limit(
        "credits",
        "Credits",
        used,
        total,
        f"{_money(used)} of {_money(total)}",
    )


def parse_activity(payload: dict[str, Any]) -> dict[str, Any] | None:
    rows = payload.get("data")
    if not isinstance(rows, list) or not rows:
        return None
    daily: dict[str, dict[str, Any]] = {}
    models: dict[str, dict[str, Any]] = {}
    total_cost = 0.0
    total_tokens = 0

    for row in rows:
        if not isinstance(row, dict):
            continue
        date = str(row.get("date") or "")[:10]
        if not date:
            continue
        cost = finite_number(row.get("usage")) or 0.0
        prompt = integer(row.get("prompt_tokens"))
        completion = integer(row.get("completion_tokens"))
        cached = integer(row.get("cached_tokens"))
        reasoning = integer(row.get("reasoning_tokens"))
        tokens = prompt + completion
        model = str(row.get("model") or "Unknown")

        day = daily.setdefault(
            date,
            {"date": date, "costUsd": 0.0, "tokens": 0, "requests": 0, "partial": False},
        )
        day["costUsd"] += cost
        day["tokens"] += tokens

        entry = models.setdefault(
            model,
            {
                "model": model,
                "costUsd": 0.0,
                "tokens": 0,
                "requests": 0,
                "inputTokens": 0,
                "cachedInputTokens": 0,
                "outputTokens": 0,
            },
        )
        entry["costUsd"] += cost
        entry["tokens"] += tokens
        entry["inputTokens"] += max(0, prompt - cached)
        entry["cachedInputTokens"] += cached
        entry["outputTokens"] += max(0, completion - reasoning)

        total_cost += cost
        total_tokens += tokens

    return {
        "scope": "account",
        "range": "30d",
        "totals": {
            "costUsd": total_cost,
            "tokens": total_tokens,
            "requests": 0,
            "inputTokens": sum(m["inputTokens"] for m in models.values()),
            "cachedInputTokens": sum(m["cachedInputTokens"] for m in models.values()),
            "outputTokens": sum(m["outputTokens"] for m in models.values()),
        },
        "daily": [daily[day] for day in sorted(daily)],
        "models": sorted(
            models.values(), key=lambda model: model["costUsd"], reverse=True
        ),
    }


def fetch_account(key: str) -> dict[str, Any]:
    payload, _ = request_json(
        KEY_URL, headers={"Authorization": f"Bearer {key}"}
    )
    key_info = parse_key(payload)
    limits = list(key_info["limits"])

    try:
        credits, _ = request_json(
            CREDITS_URL, headers={"Authorization": f"Bearer {key}"}
        )
    except urllib.error.HTTPError as exc:
        if exc.code != 403:  # a workspace-scoped management key has no account balance
            raise
    else:
        credits_limit = parse_credits(credits)
        if credits_limit:
            limits.insert(0, credits_limit)

    usage = None
    try:
        activity, _ = request_json(
            ACTIVITY_URL, headers={"Authorization": f"Bearer {key}"}
        )
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 429):
            raise
    else:
        usage = parse_activity(activity)

    return {
        "status": "ok" if limits or usage else "unavailable",
        "message": "" if limits or usage else "OpenRouter returned no limits or activity.",
        "plan": key_info["plan"],
        "limits": limits,
        "usage": usage,
    }


def collect(skip_remote: bool = False, key: str | None = None) -> dict[str, Any]:
    if skip_remote:
        account = {
            "status": "skipped",
            "message": "Account lookup skipped.",
            "plan": None,
            "limits": [],
        }
    else:
        key = api_key() if key is None else key
        if not key:
            account = {
                "status": "unavailable",
                "message": "Set OPENROUTER_API_KEY or add openrouter-api-key to KWallet.",
                "plan": None,
                "limits": [],
            }
        else:
            account = cached_account(
                PROVIDER_ID, NAME, key, lambda: fetch_account(key)
            )
    return {
        "schemaVersion": SCHEMA_VERSION,
        "provider": {"id": PROVIDER_ID, "name": NAME, "icon": ICON},
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        "account": account,
        "localActivity": empty_local_activity(),
    }
