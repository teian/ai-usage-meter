"""Find provider logins that already exist on this machine.

The daemon prefers these over asking the user to authenticate again. Only
metadata is read here; tokens stay inside the provider clients.
"""

from __future__ import annotations

import json
import os
import shutil
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .common import USER_AGENT

PROVIDER_ORDER = ("claude", "codex", "gemini", "mistral", "ollama")

# A provider is usable when ``auth`` is anything other than "none".
CLI_AUTH = "oauth"
API_KEY_AUTH = "api_key"
LOCAL_SERVER_AUTH = "local_server"


@dataclass(frozen=True)
class CliLogin:
    """Where a provider's existing login can be found.

    ``credential`` is a path only; the file is never read into this object, so
    printing a ``CliLogin`` cannot leak a token.
    """

    provider: str
    cli: str | None
    credential: Path | None
    auth: str
    detail: str = ""

    @property
    def available(self) -> bool:
        return self.auth != "none"


def _home(env_var: str, default: str) -> Path:
    return Path(os.environ.get(env_var) or Path.home() / default).expanduser()


def claude_home() -> Path:
    return _home("CLAUDE_CONFIG_DIR", ".claude")


def codex_home() -> Path:
    return _home("CODEX_HOME", ".codex")


def ollama_home() -> Path:
    return _home("OLLAMA_HOME", ".ollama")


def resolve_cli(name: str, env_var: str, extra: tuple[str, ...] = ()) -> str | None:
    """Find a CLI even when Plasma was started with a minimal PATH."""
    candidates: list[str] = []
    configured = os.environ.get(env_var, "").strip()
    if configured:
        candidates.append(configured)
    on_path = shutil.which(name)
    if on_path:
        candidates.append(on_path)
    candidates.extend(extra)
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def _credential_path(base: Path, env_var: str, filename: str) -> Path:
    configured = os.environ.get(env_var, "").strip()
    if configured:
        return Path(configured).expanduser() / filename
    return base / filename


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _discover_claude() -> CliLogin:
    cli = resolve_cli(
        "claude",
        "CLAUDE_BIN",
        (
            str(claude_home() / "local/claude"),
            str(Path.home() / ".local/bin/claude"),
            str(Path.home() / ".local/share/mise/shims/claude"),
            str(Path.home() / ".local/share/mise/installs/claude/latest/claude"),
            str(Path.home() / ".npm-global/bin/claude"),
        ),
    )
    path = _credential_path(
        claude_home(), "CLAUDE_SECURESTORAGE_CONFIG_DIR", ".credentials.json"
    )
    login = _read_json(path).get("claudeAiOauth")
    if not isinstance(login, dict) or not (
        login.get("accessToken") or login.get("refreshToken")
    ):
        return CliLogin("claude", cli, path if path.exists() else None, "none", "no saved Claude login")
    plan = login.get("subscriptionType") or login.get("rateLimitTier")
    detail = f"Claude Code login ({plan})" if plan else "Claude Code login"
    return CliLogin("claude", cli, path, CLI_AUTH, detail)


def _discover_codex() -> CliLogin:
    cli = resolve_cli(
        "codex",
        "CODEX_BIN",
        (
            str(Path.home() / ".local/bin/codex"),
            str(Path.home() / ".local/share/mise/shims/codex"),
            str(Path.home() / ".local/share/mise/installs/codex/latest/bin/codex"),
            str(Path.home() / ".npm-global/bin/codex"),
        ),
    )
    path = codex_home() / "auth.json"
    data = _read_json(path)
    tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
    if tokens or data.get("auth_mode") == "chatgpt":
        return CliLogin("codex", cli, path, CLI_AUTH, "ChatGPT login")
    if data.get("OPENAI_API_KEY"):
        return CliLogin("codex", cli, path, API_KEY_AUTH, "saved API key")
    return CliLogin("codex", cli, path if path.exists() else None, "none", "no saved Codex login")


def _ollama_server_reachable(timeout: float = 1.0) -> bool:
    host = os.environ.get("OLLAMA_HOST", "").strip() or "127.0.0.1:11434"
    if "://" not in host:
        host = f"http://{host}"
    url = f"{host.rstrip('/')}/api/version"
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status == 200
    except (OSError, ValueError, urllib.error.URLError):
        return False


def _discover_gemini() -> CliLogin:
    cli = resolve_cli(
        "gemini",
        "GEMINI_BIN",
        (
            str(Path.home() / ".local/bin/gemini"),
            str(Path.home() / ".local/share/mise/shims/gemini"),
            str(Path.home() / ".npm-global/bin/gemini"),
        ),
    )
    base = Path(os.environ.get("GEMINI_CLI_HOME", "").strip() or Path.home()) / ".gemini"
    for name in ("oauth_creds.json", "gemini-credentials.json"):
        path = base / name
        if path.exists():
            return CliLogin("gemini", cli, path, CLI_AUTH, "Gemini CLI login")
    if os.environ.get("GEMINI_API_KEY", "").strip():
        return CliLogin(
            "gemini", cli, None, API_KEY_AUTH, "GEMINI_API_KEY (quota needs a CLI login)"
        )
    return CliLogin("gemini", cli, None, "none", "run `gemini` and sign in")


def _discover_mistral() -> CliLogin:
    cli = resolve_cli(
        "vibe",
        "VIBE_BIN",
        (
            str(Path.home() / ".local/bin/vibe"),
            str(Path.home() / ".local/share/mise/shims/vibe"),
            str(Path.home() / ".npm-global/bin/vibe"),
        ),
    )
    vibe_home = Path(os.environ.get("VIBE_HOME", "").strip() or Path.home() / ".vibe")
    mechanism = vibe_home / "auth_mechanism.json"
    if _read_json(mechanism).get("mechanism") == "oidc":
        return CliLogin("mistral", cli, mechanism, CLI_AUTH, "Mistral Vibe login")
    if os.environ.get("MISTRAL_API_KEY", "").strip():
        return CliLogin("mistral", cli, None, API_KEY_AUTH, "MISTRAL_API_KEY")
    env_file = vibe_home / ".env"
    if env_file.is_file():
        try:
            text = env_file.read_text(encoding="utf-8")
        except OSError:
            text = ""
        if "MISTRAL_API_KEY" in text:
            return CliLogin("mistral", cli, env_file, API_KEY_AUTH, ".vibe/.env")
    return CliLogin("mistral", cli, None, "none", "run `aum login mistral` or set MISTRAL_API_KEY")


def _discover_ollama() -> CliLogin:
    cli = resolve_cli(
        "ollama",
        "OLLAMA_BIN",
        (
            str(Path.home() / ".local/bin/ollama"),
            "/usr/local/bin/ollama",
            "/usr/bin/ollama",
            "/opt/ollama/bin/ollama",
        ),
    )
    if _ollama_server_reachable():
        host = os.environ.get("OLLAMA_HOST", "").strip() or "127.0.0.1:11434"
        return CliLogin("ollama", cli, None, LOCAL_SERVER_AUTH, f"local server {host}")
    key = os.environ.get("OLLAMA_API_KEY", "").strip()
    if key:
        return CliLogin("ollama", cli, None, API_KEY_AUTH, "OLLAMA_API_KEY")
    key_file = os.environ.get("OLLAMA_API_KEY_FILE", "").strip()
    if key_file and Path(key_file).expanduser().is_file():
        return CliLogin("ollama", cli, Path(key_file).expanduser(), API_KEY_AUTH, "OLLAMA_API_KEY_FILE")
    return CliLogin("ollama", cli, None, "none", "run `ollama signin` or set OLLAMA_API_KEY")


def discover_cli_logins() -> dict[str, CliLogin]:
    """Return one entry per supported provider, in display order."""
    found = {
        "claude": _discover_claude(),
        "codex": _discover_codex(),
        "gemini": _discover_gemini(),
        "mistral": _discover_mistral(),
        "ollama": _discover_ollama(),
    }
    return {provider: found[provider] for provider in PROVIDER_ORDER}


def format_cli_logins(logins: dict[str, CliLogin] | None = None) -> list[str]:
    """Human-readable lines for ``doctor``; never includes secret values."""
    logins = logins or discover_cli_logins()
    lines = []
    for provider in PROVIDER_ORDER:
        login = logins[provider]
        status = login.detail if login.available else f"not configured ({login.detail})"
        if login.credential is not None and login.available:
            status += f" [{login.credential}]"
        cli = f" CLI {login.cli}" if login.cli else " CLI not found"
        lines.append(f"  {provider}: {status};{cli}")
    return lines
