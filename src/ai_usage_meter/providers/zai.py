"""Z.ai GLM Coding Plan session/weekly limits and web-search quota.

Z.ai has no CLI login to reuse, so the key comes from ``ZAI_API_KEY``,
``Z_AI_API_KEY``, ``ZHIPUAI_API_KEY``, a key file, or KWallet.
"""

from __future__ import annotations

import urllib.error
from datetime import datetime, timezone
from typing import Any

from .common import cached_account, empty_local_activity, finite_number
from .http import request_json
from .keys import configured_key

SCHEMA_VERSION = 1
PROVIDER_ID = "zai"
NAME = "Z.ai"
ICON = "applications-internet"
QUOTA_URL = "https://api.z.ai/api/monitor/usage/quota/limit"
SUBSCRIPTION_URL = "https://api.z.ai/api/biz/subscription/list"

UNIT_MS = {
    3: 60 * 60 * 1000,
    4: 24 * 60 * 60 * 1000,
    6: 7 * 24 * 60 * 60 * 1000,
    5: 30 * 24 * 60 * 60 * 1000,
}


def api_key() -> str:
    return configured_key(
        ("ZAI_API_KEY", "Z_AI_API_KEY", "ZHIPUAI_API_KEY"),
        "ZAI_API_KEY_FILE",
        "zai-api-key",
    )


def _container(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else payload


def _epoch_ms(value: Any) -> str | None:
    number = finite_number(value)
    if not number:
        return None
    try:
        return datetime.fromtimestamp(number / 1000, timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return None


def _window_minutes(entry: dict[str, Any]) -> int | None:
    unit = finite_number(entry.get("unit"))
    number = finite_number(entry.get("number"))
    if unit is None or number is None or number <= 0:
        return None
    unit_ms = UNIT_MS.get(int(unit))
    if unit_ms is None:
        return None
    return max(1, int(unit_ms * number / 60000))


def parse_limits(payload: dict[str, Any]) -> list[dict[str, Any]]:
    container = _container(payload)
    entries = container.get("limits")
    if not isinstance(entries, list):
        return []
    limits: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        kind = str(entry.get("type") or entry.get("name") or "")
        if kind in ("CREDIT_LIMIT", "TOKENS_LIMIT"):
            percent = finite_number(entry.get("percentage"))
            minutes = _window_minutes(entry)
            if percent is None or minutes is None:
                continue
            percent = min(100.0, max(0.0, percent))
            label = "Session" if minutes < 1440 else "Weekly"
            limits.append(
                {
                    "id": f"{kind.lower()}:{minutes}",
                    "label": label,
                    "usedPercent": percent,
                    "windowMinutes": minutes,
                    "resetsAt": _epoch_ms(entry.get("nextResetTime")),
                    "detail": f"{100 - percent:g}% remaining",
                }
            )
        elif kind == "TIME_LIMIT":
            used = finite_number(entry.get("currentValue"))
            limit = finite_number(entry.get("usage"))
            if used is None or limit is None or limit <= 0:
                continue
            used = max(0.0, used)
            limits.append(
                {
                    "id": "web-searches",
                    "label": "Web Searches",
                    "usedPercent": min(100.0, used / limit * 100),
                    "windowMinutes": None,
                    "resetsAt": _epoch_ms(entry.get("nextResetTime")),
                    "detail": f"{used:g} of {limit:g} searches",
                }
            )
    return limits


def parse_plan(payload: dict[str, Any]) -> str | None:
    data = payload.get("data")
    if isinstance(data, list) and data and isinstance(data[0], dict):
        name = data[0].get("productName")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return None


def fetch_account(key: str) -> dict[str, Any]:
    payload, _ = request_json(
        QUOTA_URL, headers={"Authorization": f"Bearer {key}"}
    )
    if payload.get("success") is False:
        message = str(payload.get("msg") or "").strip()
        if "coding plan" in message.lower():
            return {
                "status": "unavailable",
                "message": "No active GLM Coding Plan. Subscribe at z.ai/subscribe to see usage.",
                "plan": None,
                "limits": [],
            }
        if payload.get("code") == 401:
            return {
                "status": "error",
                "message": "Z.ai rejected the API key.",
                "plan": None,
                "limits": [],
            }
        return {
            "status": "error",
            "message": message or "Z.ai returned an error.",
            "plan": None,
            "limits": [],
        }

    limits = parse_limits(payload)
    plan = None
    try:
        subscription, _ = request_json(
            SUBSCRIPTION_URL, headers={"Authorization": f"Bearer {key}"}
        )
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 429):
            raise
    else:
        plan = parse_plan(subscription)

    return {
        "status": "ok" if limits else "unavailable",
        "message": "" if limits else "Z.ai returned no usage limits.",
        "plan": plan,
        "limits": limits,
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
                "message": "Set ZAI_API_KEY or add zai-api-key to KWallet.",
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
