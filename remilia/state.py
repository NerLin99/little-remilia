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
