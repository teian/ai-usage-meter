"""API-key resolution for providers without a CLI login.

Resolution order is environment variables, a key file named by an env var,
then KWallet. The wallet is only read when it is already unlocked, so a
background refresh never pops an unlock dialog.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

KWALLET_FOLDERS = ("AI Usage Meter", "ai-usage")
KWALLET_SERVICES = (
    ("org.kde.kwalletd6", "/modules/kwalletd6"),
    ("org.kde.kwalletd5", "/modules/kwalletd5"),
    ("org.kde.kwalletd", "/modules/kwalletd"),
)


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


def kwallet_entry(entry: str, folders: tuple[str, ...] = KWALLET_FOLDERS) -> str:
    query = kwallet_query_path()
    wallet = kwallet_wallet()
    if not query or not kwallet_is_open(wallet):
        return ""
    for folder in folders:
        try:
            result = subprocess.run(
                [query, "-r", entry, "-f", folder, wallet],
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


def store_kwallet_entry(
    entry: str, value: str, folder: str = KWALLET_FOLDERS[0]
) -> bool:
    """Write an API key through ``kwallet-query`` without putting it in argv."""
    query = kwallet_query_path()
    if not query or not value:
        return False
    try:
        result = subprocess.run(
            [query, "-w", entry, "-f", folder, kwallet_wallet()],
            input=value + "\n",
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def configured_key(
    env_vars: tuple[str, ...],
    file_env: str | None = None,
    kwallet_name: str | None = None,
) -> str:
    for variable in env_vars:
        value = os.environ.get(variable, "").strip()
        if value:
            return value
    if file_env:
        configured = os.environ.get(file_env, "").strip()
        if configured:
            try:
                value = Path(configured).expanduser().read_text(encoding="utf-8").strip()
            except OSError:
                value = ""
            if value:
                return value
    if kwallet_name:
        return kwallet_entry(kwallet_name)
    return ""
