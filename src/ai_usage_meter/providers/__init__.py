"""Provider discovery and clients.

Setup must not require logging in twice: credentials already managed by an
installed CLI are discovered first and used directly. KWallet is the fallback
for secrets that cannot be derived from a CLI.
"""

from __future__ import annotations

from .discovery import CliLogin, discover_cli_logins, format_cli_logins

__all__ = ["CliLogin", "discover_cli_logins", "format_cli_logins"]
