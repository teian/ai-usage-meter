"""Use the Mistral Vibe CLI's own sign-in through its app server.

Vibe signs in with OAuth and keeps the tokens in the system keyring. They
rotate on refresh, so this client never reads or stores them: it asks
``vibe-app-server`` for request headers and leaves storage and renewal to Vibe.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import tempfile
import time
import webbrowser
from contextlib import suppress
from pathlib import Path
from typing import Any, Callable

from .. import __version__
from .codex import RpcError, rpc_request
from .discovery import resolve_cli

# The server loads a large Python runtime; a cold start takes several seconds.
START_TIMEOUT = 20
REQUEST_TIMEOUT = 15
LOGIN_TIMEOUT = 300
POLL_INTERVAL = 1.0


class VibeError(OSError):
    """A lookup through Vibe failed; retrying later may help."""


class LoginRequired(VibeError):
    """Vibe has no usable sign-in, so the user has to sign in again."""


def vibe_home() -> Path:
    configured = os.environ.get("VIBE_HOME", "").strip()
    return Path(configured).expanduser() if configured else Path.home() / ".vibe"


def resolve_app_server() -> str | None:
    """Find the app server even when Plasma was started with a minimal PATH."""
    return resolve_cli(
        "vibe-app-server",
        "VIBE_APP_SERVER_BIN",
        (
            str(Path.home() / ".local/bin/vibe-app-server"),
            str(Path.home() / ".local/share/mise/shims/vibe-app-server"),
        ),
    )


def signed_in() -> bool:
    """Whether Vibe recorded an OAuth sign-in. The file holds no secret."""
    try:
        data = json.loads(
            (vibe_home() / "auth_mechanism.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and data.get("mechanism") == "oidc"


class AppServer:
    """One short-lived ``vibe-app-server`` connection that opens no session."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None
        self._next_id = 0

    def __enter__(self) -> "AppServer":
        executable = resolve_app_server()
        if executable is None:
            raise VibeError("vibe-app-server was not found.")
        # stderr must not fill a pipe nobody reads; its content is not shown
        # because it is not guaranteed to be free of account data.
        self._diagnostics = tempfile.TemporaryFile()
        try:
            self._proc = subprocess.Popen(
                [executable, "--no-target-preload", "--disable-external-monitoring"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._diagnostics,
                text=True,
                encoding="utf-8",
                errors="replace",
                start_new_session=True,
                cwd=Path.home(),
            )
            self.request(
                "initialize",
                {"clientInfo": {"name": "ai-usage-meter", "version": __version__}},
                timeout=START_TIMEOUT,
            )
            assert self._proc.stdin is not None
            self._proc.stdin.write(
                json.dumps({"method": "initialized", "params": {}}) + "\n"
            )
            self._proc.stdin.flush()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def request(
        self, method: str, params: dict[str, Any], timeout: float = REQUEST_TIMEOUT
    ) -> dict[str, Any]:
        assert self._proc is not None
        self._next_id += 1
        try:
            return rpc_request(self._proc, self._next_id, method, params, timeout)
        except RpcError as exc:
            text = str(exc)
            if "re-login required" in text or "explicitly re-login" in text:
                raise LoginRequired("The Mistral Vibe sign-in has expired.") from exc
            raise VibeError(f"Mistral Vibe did not answer {method}.") from exc

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            # Closing stdin lets Vibe finish a token write before it exits.
            with suppress(OSError):
                proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                with suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            reader = getattr(proc, "_rpc_reader", None)
            if reader is not None:
                reader.thread.join(timeout=1)
            proc.stdout.close()
        self._diagnostics.close()


def auth_headers(url: str) -> dict[str, str]:
    """Request headers for one Mistral URL, renewed by Vibe when needed."""
    with AppServer() as server:
        headers = server.request("setup/oidc-headers", {"url": url}).get("headers")
    if not isinstance(headers, dict) or not headers.get("Authorization"):
        raise VibeError("Mistral Vibe returned no credentials.")
    return {str(name): str(value) for name, value in headers.items()}


def login(
    notify: Callable[[str], None] = print,
    open_url: Callable[[str], Any] = webbrowser.open,
    timeout: float = LOGIN_TIMEOUT,
) -> None:
    """Run Vibe's browser sign-in and wait until it is finished."""
    with AppServer() as server:
        attempt = server.request("setup/oidc-start", {}).get("attemptId")
        if not attempt:
            raise VibeError("Mistral Vibe could not start the sign-in.")
        opened = ""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            state = server.request("setup/oidc-poll", {"attemptId": attempt})
            status = state.get("status")
            if status == "completed":
                return
            if status == "failed":
                raise VibeError(str(state.get("detail") or "The sign-in failed."))
            # Vibe falls back to a device code when its callback port is busy.
            url = str(
                state.get("authorizationUrl")
                or state.get("verificationUriComplete")
                or state.get("verificationUri")
                or ""
            )
            if url.startswith("https://") and url != opened:
                opened = url
                if state.get("userCode"):
                    notify(f"Confirm this code in the browser: {state['userCode']}")
                notify(f"Sign in to Mistral in your browser: {url}")
                open_url(url)
            time.sleep(POLL_INTERVAL)
        with suppress(VibeError):
            server.request("setup/oidc-cancel", {"attemptId": attempt})
    raise VibeError("The sign-in was not finished in time.")
