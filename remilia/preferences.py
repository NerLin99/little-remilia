"""Validation helpers and user-selectable timing presets."""
from __future__ import annotations

import math

from remilia.state import FollowMode

DEFAULT_REST_INTERVAL_MIN = 45
DEFAULT_AUTO_DRAW_MIN = 10
DEFAULT_AUTO_DRAW_MAX = 18

REST_INTERVAL_PRESETS = (25, 45, 60, 90)
AUTO_DRAW_PRESETS = ((5, 10), (10, 18), (20, 30), (45, 60))


def mapping_value(value) -> dict:
    """Return JSON objects as dictionaries and reject other JSON root types."""
    return value if isinstance(value, dict) else {}


def bounded_bool(value, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes", "on", "1"}:
            return True
        if normalized in {"false", "no", "off", "0"}:
            return False
    return default


def bounded_int(value, default: int, minimum: int, maximum: int) -> int:
    if isinstance(value, bool):
        value = default
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def bounded_float(value, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        parsed = default
    if not math.isfinite(parsed):
        parsed = default
    return max(minimum, min(maximum, parsed))


def follow_mode_value(value, default: FollowMode = FollowMode.CURSOR) -> FollowMode:
    # The menu hands us a FollowMode member directly; str() on a str-enum
    # member yields "FollowMode.OFF" (not "off"), so handle it first.
    if isinstance(value, FollowMode):
        return value
    try:
        return FollowMode(str(value))
    except ValueError:
        return default


def auto_draw_range(settings: dict) -> tuple[int, int]:
    settings = mapping_value(settings)
    minimum = bounded_int(
        settings.get("auto_draw_min_min"), DEFAULT_AUTO_DRAW_MIN, 1, 180
    )
    maximum = bounded_int(
        settings.get("auto_draw_max_min"), DEFAULT_AUTO_DRAW_MAX, 1, 180
    )
    if maximum < minimum:
        minimum, maximum = maximum, minimum
    return minimum, maximum
