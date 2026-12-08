"""Tests for preference validation helpers."""
from __future__ import annotations

import unittest

from remilia.preferences import follow_mode_value
from remilia.state import FollowMode


class FollowModeValueTest(unittest.TestCase):
    def test_accepts_enum_member(self) -> None:
        self.assertIs(follow_mode_value(FollowMode.OFF), FollowMode.OFF)
        self.assertIs(follow_mode_value(FollowMode.BOTH), FollowMode.BOTH)

    def test_accepts_config_string(self) -> None:
        self.assertIs(follow_mode_value("off"), FollowMode.OFF)
        self.assertIs(follow_mode_value("codex"), FollowMode.CODEX)
        self.assertIs(follow_mode_value("dsh"), FollowMode.DSH)

    def test_unknown_falls_back_to_default(self) -> None:
        self.assertIs(follow_mode_value("nope"), FollowMode.CURSOR)
        self.assertIs(follow_mode_value("nope", FollowMode.BOTH), FollowMode.BOTH)


if __name__ == "__main__":
    unittest.main()
