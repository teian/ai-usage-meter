"""Command line entry point.

``ai-usage-meter`` will grow into the JSON usage export. For now it exposes the
secret-store diagnostics needed to verify the KWallet integration.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone

from .daemon import DEFAULT_MAX_AGE, PROVIDERS, is_fresh, read_status, refresh
from .providers import discover_cli_logins, format_cli_logins
from .secrets import (
    FileStore,
    KWalletStore,
    KWalletUnavailable,
    SecretError,
    create_secret_store,
)

_SELFTEST_KEY = "__selftest__"


def _print_providers() -> None:
    print("providers:")
    for line in format_cli_logins(discover_cli_logins()):
        print(line)


async def _backend_info(args: argparse.Namespace) -> int:
    available = await KWalletStore.is_available()
    print(f"kwallet: {'available' if available else 'unavailable'}")
    if available:
        print("  service: org.kde.kwalletd6 (or kwalletd5)")
        print(f"  wallet:  {KWalletStore().wallet}")
        print(f"  folder:  {KWalletStore().folder}")
    store = await create_secret_store(args.backend)
    print(f"selected: {type(store).__name__}")
    print(f"encrypted: {getattr(store, 'encrypted', True)}")
    if isinstance(store, FileStore):
        print(f"  path: {store.path}")
    await store.close()
    _print_providers()
    return 0


async def _providers(args: argparse.Namespace) -> int:
    _print_providers()
    return 0


def _dump(envelope: dict, pretty: bool) -> None:
    print(
        json.dumps(
            envelope,
            indent=2 if pretty else None,
            separators=None if pretty else (",", ":"),
            sort_keys=pretty,
        )
    )


async def _status(args: argparse.Namespace) -> int:
    envelope = read_status()
    if not args.no_refresh and not is_fresh(envelope, args.max_age):
        envelope = refresh(["ollama"])
    if envelope is None:
        envelope = {
            "schemaVersion": 1,
            "updatedAt": datetime.now(timezone.utc).isoformat(),
            "availableProviders": {},
            "providers": [],
        }
    _dump(envelope, args.pretty)
    return 0


async def _refresh(args: argparse.Namespace) -> int:
    envelope = refresh(list(args.provider or ["ollama"]))
    _dump(envelope, args.pretty)
    return 0


async def _selftest(args: argparse.Namespace) -> int:
    store = await create_secret_store(args.backend)
    token = os.urandom(16).hex().encode("ascii")
    try:
        await store.set(_SELFTEST_KEY, token)
        got = await store.get(_SELFTEST_KEY)
        if got != token:
            print(f"FAIL: wrote {token!r}, read {got!r}", file=sys.stderr)
            return 1
        await store.delete(_SELFTEST_KEY)
        if await store.get(_SELFTEST_KEY) is not None:
            print("FAIL: value still present after delete", file=sys.stderr)
            return 1
    finally:
        await store.close()
    print(f"ok: {type(store).__name__} round trip")
    return 0


async def _list(args: argparse.Namespace) -> int:
    store = await create_secret_store(args.backend)
    try:
        for key in await store.keys():
            print(key)
    finally:
        await store.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-usage-meter")
    parser.add_argument(
        "--backend",
        choices=("auto", "kwallet", "file"),
        default="auto",
        help="secret backend (default: auto, KWallet first)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="show the secret backend and detected CLI logins")
    sub.add_parser("providers", help="show provider logins already set up by their CLIs")
    sub.add_parser("selftest", help="write/read/delete a test secret")

    status = sub.add_parser(
        "status", help="print the usage snapshot, refreshing it when stale"
    )
    status.add_argument(
        "--json", action="store_true", help="JSON output (the contract used by QML)"
    )
    status.add_argument("--pretty", action="store_true", help="indent JSON")
    status.add_argument(
        "--max-age",
        type=float,
        default=DEFAULT_MAX_AGE,
        help=f"seconds before refreshing (default {DEFAULT_MAX_AGE}; -1 never)",
    )
    status.add_argument(
        "--no-refresh",
        action="store_true",
        help="print the last snapshot without fetching",
    )

    refresh_parser = sub.add_parser("refresh", help="fetch usage and write a snapshot")
    refresh_parser.add_argument(
        "--provider",
        action="append",
        choices=tuple(PROVIDERS),
        dest="provider",
        help="provider to refresh (default: ollama)",
    )
    refresh_parser.add_argument("--pretty", action="store_true", help="indent JSON")

    secrets = sub.add_parser("secrets", help="inspect stored secrets")
    secrets_sub = secrets.add_subparsers(dest="secrets_command", required=True)
    secrets_sub.add_parser("list", help="list stored keys (never values)")
    secrets_sub.add_parser("selftest", help="write/read/delete a test secret")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "doctor":
        coro = _backend_info(args)
    elif args.command == "providers":
        coro = _providers(args)
    elif args.command == "status":
        coro = _status(args)
    elif args.command == "refresh":
        coro = _refresh(args)
    elif args.command == "selftest" or getattr(args, "secrets_command", None) == "selftest":
        coro = _selftest(args)
    elif getattr(args, "secrets_command", None) == "list":
        coro = _list(args)
    else:  # pragma: no cover - argparse enforces this
        raise SystemExit(2)

    try:
        return asyncio.run(coro)
    except (SecretError, KWalletUnavailable, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
