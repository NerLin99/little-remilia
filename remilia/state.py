"""Explicit activity states for timer-safe pet behavior."""
from __future__ import annotations

from enum import Enum, auto


class PetState(Enum):
    IDLE = auto()
    DRAW_HOLD = auto()
    DRAW_EXPECT = auto()
    DRAW_PAINT = auto()

    @property
    def is_busy(self) -> bool:
        return self is not PetState.IDLE


class AgentStatus(Enum):
    """Unified agent activity. Independent from local drawing / idle fidget."""

    UNKNOWN = auto()  # not connected, or last status may be stale
    IDLE = auto()
    RUNNING = auto()
    WAITING = auto()
    READY = auto()  # turn finished, waiting to be viewed
    FAILED = auto()
    INTERRUPTED = auto()


class FollowMode(str, Enum):
    BOTH = "both"
    CURSOR = "cursor"
    CODEX = "codex"
    DSH = "dsh"
    OFF = "off"
