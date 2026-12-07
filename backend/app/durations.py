"""Durations set in .env, and how they are shown to the owner."""

from __future__ import annotations

import math
import os


def seconds_from_env(name: str, default: float) -> float:
    """A non-negative number of seconds. A wrong value stops the start instead of being guessed."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a number of seconds, got {raw!r}")
    return value


def format_duration_ro(seconds: float) -> str:
    if seconds == 3600:
        return "1 oră"
    if seconds and seconds % 3600 == 0:
        return f"{seconds / 3600:.0f} h"
    if seconds and seconds % 60 == 0 and seconds >= 120:
        return f"{seconds / 60:.0f} min"
    return f"{seconds:g} s"
