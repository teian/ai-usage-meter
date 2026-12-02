"""Usage snapshots and the JSON contract consumed by the applet.

The applet runs ``aum status --json --max-age 300``. That prints the last
snapshot and refreshes it when it is older than the allowed age, so a separate
long-running daemon is optional for the first provider.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .paths import state_dir
from .providers.claude import collect as collect_claude
from .providers.codex import collect as collect_codex
from .providers.gemini import collect as collect_gemini
from .providers.mistral import collect as collect_mistral
from .providers.ollama import collect as collect_ollama
from .providers.openrouter import collect as collect_openrouter
from .providers.zai import collect as collect_zai

SCHEMA_VERSION = 1
DEFAULT_MAX_AGE = 300

PROVIDERS: dict[str, tuple[str, Callable[..., dict[str, Any]]]] = {
    "codex": ("Codex", collect_codex),
    "claude": ("Claude", collect_claude),
    "gemini": ("Gemini", collect_gemini),
    "mistral": ("Mistral", collect_mistral),
    "openrouter": ("OpenRouter", collect_openrouter),
    "ollama": ("Ollama", collect_ollama),
    "zai": ("z.AI", collect_zai),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def status_path() -> Path:
    return state_dir() / "status.json"


def read_status() -> dict[str, Any] | None:
    try:
        data = json.loads(status_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schemaVersion") != SCHEMA_VERSION:
        return None
    return data


def write_status(envelope: dict[str, Any]) -> None:
    path = status_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".status-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(envelope, handle, separators=(",", ":"), sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _error_record(provider: str, name: str, exc: BaseException) -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "provider": {"id": provider, "name": name},
        "updatedAt": _now(),
        "account": {
            "status": "error",
            "message": f"{name} collection failed ({type(exc).__name__}).",
            "plan": None,
            "limits": [],
        },
        "localActivity": {
            "scope": "none",
            "totals": {},
            "daily": [],
            "models": [],
        },
    }


def refresh(
    providers: list[str] | None = None,
    skip_remote: bool = False,
) -> dict[str, Any]:
    """Collect the requested providers and write one atomic snapshot."""
    selected = providers or list(PROVIDERS)
    existing = read_status() or {}
    merged: dict[str, dict[str, Any]] = {}
    for record in existing.get("providers", []):
        if not isinstance(record, dict):
            continue
        provider = record.get("provider") if isinstance(record.get("provider"), dict) else {}
        provider_id = provider.get("id")
        if isinstance(provider_id, str) and provider_id:
            merged[provider_id] = record

    for provider in selected:
        entry = PROVIDERS.get(provider)
        if entry is None:
            continue
        name, collector = entry
        try:
            record = collector(skip_remote=skip_remote)
        except Exception as exc:  # one provider must not break the envelope
            record = _error_record(provider, name, exc)
        merged[provider] = record

    order = [provider for provider in PROVIDERS if provider in merged]
    order += [provider for provider in merged if provider not in PROVIDERS]
    records = [merged[provider] for provider in order]
    available: dict[str, bool] = {}
    for record in records:
        provider = record.get("provider") if isinstance(record.get("provider"), dict) else {}
        account = record.get("account") if isinstance(record.get("account"), dict) else {}
        provider_id = provider.get("id")
        if isinstance(provider_id, str) and provider_id:
            available[provider_id] = account.get("status") == "ok"

    envelope = {
        "schemaVersion": SCHEMA_VERSION,
        "updatedAt": _now(),
        "availableProviders": available,
        "providers": records,
    }
    write_status(envelope)
    return envelope


def age_seconds(envelope: dict[str, Any] | None) -> float | None:
    if not envelope:
        return None
    try:
        updated = datetime.fromisoformat(str(envelope.get("updatedAt", "")))
    except (TypeError, ValueError, OverflowError):
        return None
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    return max(0.0, (datetime.now(timezone.utc) - updated).total_seconds())


def is_fresh(envelope: dict[str, Any] | None, max_age: float = DEFAULT_MAX_AGE) -> bool:
    if envelope is None:
        return False
    if max_age < 0:
        return True
    age = age_seconds(envelope)
    return age is not None and age <= max_age
