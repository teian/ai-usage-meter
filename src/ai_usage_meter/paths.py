"""XDG paths used by the daemon, CLI, and widget."""

from __future__ import annotations

import os
from pathlib import Path

APP = "ai-usage-meter"


def _xdg(env_var: str, fallback: str) -> Path:
    value = os.environ.get(env_var)
    if value:
        return Path(value) / APP
    return Path.home() / fallback / APP


def config_dir() -> Path:
    """``$XDG_CONFIG_HOME/ai-usage-meter`` (layout, accounts, settings)."""
    return _xdg("XDG_CONFIG_HOME", ".config")


def state_dir() -> Path:
    """``$XDG_STATE_HOME/ai-usage-meter`` (snapshots, history, file fallback)."""
    return _xdg("XDG_STATE_HOME", ".local/state")


def cache_dir() -> Path:
    """``$XDG_CACHE_HOME/ai-usage-meter`` (non-essential cache)."""
    return _xdg("XDG_CACHE_HOME", ".cache")


def data_dir() -> Path:
    """``$XDG_DATA_HOME/ai-usage-meter``."""
    return _xdg("XDG_DATA_HOME", ".local/share")
