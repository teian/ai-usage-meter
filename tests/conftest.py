from __future__ import annotations

import pytest

from ai_usage_meter.providers import claude


@pytest.fixture(autouse=True)
def no_claude_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests away from the developer's installed, signed-in Claude CLI.

    Its real usage would end up in the results. Tests that cover the CLI
    lookup patch ``resolve_claude`` or ``fetch_cli_limits`` themselves.
    """
    monkeypatch.setattr(claude, "resolve_claude", lambda: None)
