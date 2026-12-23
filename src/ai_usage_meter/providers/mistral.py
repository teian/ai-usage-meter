"""Mistral Vibe / Work monthly allowance.

Mistral has no public usage API, but its Vibe CLI reads the platform billing
routes directly: ``/v1/billing/budget`` reports the Vibe & Studio and (when
present) API monthly budgets, and ``/v1/billing/subscription`` names the plan.
The Vibe CLI's own OAuth sign-in is used first. Without one, an API key comes
from ``MISTRAL_API_KEY``, ``$VIBE_HOME/.env``, or KWallet.
"""

from __future__ import annotations

import os
import urllib.error
from datetime import datetime, timezone
from typing import Any

from . import vibe
from .common import cached_account, empty_local_activity, finite_number
from .http import request_json
from .keys import kwallet_entry

SCHEMA_VERSION = 1
PROVIDER_ID = "mistral"
NAME = "Mistral"
ICON = "applications-internet"
API_BASE = "https://api.mistral.ai/v1"
BUDGET_URL = f"{API_BASE}/billing/budget"
SUBSCRIPTION_URL = f"{API_BASE}/billing/subscription"
API_KEY_ENV = "MISTRAL_API_KEY"
KWALLET_ENTRY = "mistral-api-key"
# Cache identity of the sign-in; Vibe never hands out a stable account secret.
LOGIN_IDENTITY = "vibe-login"


def _dotenv_key() -> str:
    path = vibe.vibe_home() / ".env"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:].strip()
        if line.startswith(f"{API_KEY_ENV}="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            if value:
                return value
    return ""


def api_key() -> str:
    key = os.environ.get(API_KEY_ENV, "").strip()
    if key:
        return key
    return _dotenv_key() or kwallet_entry(KWALLET_ENTRY)


def _iso(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).isoformat()
    except ValueError:
        return None


def _budget_limit(
    identifier: str, label: str, payload: dict[str, Any]
) -> dict[str, Any] | None:
    usage = finite_number(payload.get("usage_percentage"))
    if usage is None:
        return None
    initial = finite_number(payload.get("initial_budget"))
    if initial is not None and initial <= 0:
        return None
    detail = f"{usage:g}% of monthly allowance"
    if payload.get("payg_enabled"):
        detail += " · pay-as-you-go"
    return {
        "id": identifier,
        "label": label,
        "usedPercent": min(100.0, max(0.0, usage)),
        "windowMinutes": None,
        "resetsAt": _iso(payload.get("reset_at")),
        "detail": detail,
    }


def parse_budget(payload: dict[str, Any]) -> list[dict[str, Any]]:
    limits = []
    for key, label in (("vibe_budget", "Vibe & Studio"), ("api_budget", "API")):
        entry = payload.get(key)
        if isinstance(entry, dict):
            limit = _budget_limit(key, label, entry)
            if limit:
                limits.append(limit)
    return limits


def parse_plan(payload: dict[str, Any]) -> str | None:
    name = payload.get("plan_name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return None


def fetch_account(key: str) -> dict[str, Any]:
    return fetch_billing({"Authorization": f"Bearer {key}"})


def fetch_login_account() -> dict[str, Any]:
    """Read the account through Vibe's sign-in, or a key once that expired."""
    try:
        headers = vibe.auth_headers(BUDGET_URL)
    except vibe.LoginRequired:
        key = api_key()
        if key:
            return fetch_account(key)
        return setup_account("Your Mistral Vibe sign-in has expired.", "login")
    return fetch_billing(headers)


def setup_account(message: str, action: str) -> dict[str, Any]:
    """An account the user still has to set up; the applet offers ``action``."""
    return {
        "status": "unavailable",
        "message": message,
        "setup": action,
        "plan": None,
        "limits": [],
    }


def missing_credentials() -> dict[str, Any]:
    if vibe.resolve_app_server():
        return setup_account("Sign in to Mistral to see your allowance.", "login")
    return setup_account(
        "Install the Mistral Vibe CLI to sign in, "
        "or store a Mistral API key in the settings.",
        "settings",
    )


def fetch_billing(headers: dict[str, str]) -> dict[str, Any]:
    limits: list[dict[str, Any]] = []
    budget_error = ""

    try:
        budget, _ = request_json(BUDGET_URL, headers=headers)
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            budget_error = (
                "This Mistral account or API key lacks the "
                "see_org_inference_usage permission."
            )
        elif exc.code == 404:
            budget_error = "Mistral billing is not available for this account."
        else:
            raise
    else:
        limits = parse_budget(budget)

    plan = None
    try:
        subscription, _ = request_json(SUBSCRIPTION_URL, headers=headers)
    except urllib.error.HTTPError:
        # The plan is optional; keep any budget data we already have.
        subscription = None
    if subscription is not None:
        plan = parse_plan(subscription)

    if limits:
        return {"status": "ok", "message": "", "plan": plan, "limits": limits}
    if budget_error:
        return {"status": "error", "message": budget_error, "plan": plan, "limits": []}
    return {
        "status": "unavailable",
        "message": "Mistral returned no subscription budget.",
        "plan": plan,
        "limits": [],
    }


def collect(skip_remote: bool = False, key: str | None = None) -> dict[str, Any]:
    if skip_remote:
        account = {
            "status": "skipped",
            "message": "Account lookup skipped.",
            "plan": None,
            "limits": [],
        }
    elif key is None and vibe.signed_in() and vibe.resolve_app_server():
        account = cached_account(
            PROVIDER_ID, NAME, LOGIN_IDENTITY, fetch_login_account
        )
    else:
        key = api_key() if key is None else key
        if not key:
            account = missing_credentials()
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
