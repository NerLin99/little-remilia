"""Tests for the local DSH session_projcache adapter."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from remilia.dsh_adapter import STALE_AFTER_SEC, read_dsh_status
from remilia.state import AgentStatus


def _projcache(
    *,
    session_id: str = "session-aaa",
    cwd: str = "/tmp/site",
    turn_open: bool = False,
    last_turn: int | None = 1,
    last_step_kind: str | None = "end",
    open_step=None,
    pending_calls: dict | None = None,
    active_questions: list | None = None,
    pending_forge: list | None = None,
    title: str | None = "demo",
    blank: bool = False,
    last_message_ms: float | None = None,
    goal_failure=None,
    failed_attempt: bool = False,
    ending=None,
) -> dict:
    now_ms = int(time.time() * 1000)
    if last_message_ms is None:
        last_message_ms = now_ms
    boundary = {
        "openTurnStartSeq": 1 if turn_open else None,
        "lastStepStartSeq": 10,
        "lastStepBoundary": (
            {"kind": last_step_kind, "seq": 11} if last_step_kind else None
        ),
        "lastTurn": last_turn,
    }
    return {
        "version": 7,
        "record": {
            "identity": {
                "formatVersion": 4,
                "createdAt": now_ms,
                "cwd": cwd,
                "isSeeded": False,
                "inheritedEventCount": 0,
            },
            "rows": {
                "workingDirectory": {"ver": 1, "seq": 1, "val": cwd},
                "approvalState": {
                    "ver": 1,
                    "seq": 1,
                    "val": {"policy": "ask", "turnOpen": turn_open},
                },
                "sessionStats": {
                    "ver": 1,
                    "seq": 1,
                    "val": {
                        "turns": last_turn or 0,
                        "steps": 1,
                        "llmMs": 1,
                        "toolMs": 1,
                        "ttftMs": 1,
                        "ttftSteps": 1,
                        "decodeMs": 1,
                        "decodeTokens": 1,
                        "lastTurn": last_turn,
                        "openStep": open_step,
                        "pendingCalls": pending_calls or {},
                    },
                },
                "turnBoundary": {"ver": 1, "seq": 1, "val": boundary},
                "userQuestions": {
                    "ver": 1,
                    "seq": 1,
                    "val": {
                        "inheritedEventCount": 0,
                        "timed": False,
                        "questions": {
                            "active": active_questions or [],
                            "settled": [],
                        },
                    },
                },
                "forgeChangeRequests": {
                    "ver": 1,
                    "seq": 1,
                    "val": {"pending": pending_forge or [], "bindings": [], "pushes": []},
                },
                "actionCards": {
                    "ver": 1,
                    "seq": 1,
                    "val": {
                        "inheritedEventCount": 0,
                        "view": {"proposals": {}, "decisions": {}},
                        "calls": {},
                        "admittedTurn": None,
                        "pendingStatus": {},
                        "queued": 0,
                    },
                },
                "goal": {
                    "ver": 1,
                    "seq": 1,
                    "val": {
                        "current": None,
                        "seenGoalIds": [],
                        "failure": goal_failure,
                    },
                },
                "conversationContinuation": {
                    "ver": 1,
                    "seq": 1,
                    "val": {
                        "admitted": True,
                        "failedAttempt": failed_attempt,
                        "ending": ending,
                    },
                },
                "timeContext": {
                    "ver": 1,
                    "seq": 1,
                    "val": {"lastMessageTime": last_message_ms},
                },
                "title": {"ver": 1, "seq": 1, "val": title},
                "turnOutline": {
                    "ver": 1,
                    "seq": 1,
                    "val": {
                        "turns": [
                            {
                                "turn": last_turn or 1,
                                "seq": 1,
                                "prompt": "hello",
                                "response": "world",
                            }
                        ]
                        if last_turn
                        else [],
                        "draft": "",
                    },
                },
                "sessionListMetadata": {
                    "ver": 1,
                    "seq": 1,
                    "val": {"blank": blank, "lastPromptAt": last_message_ms},
                },
            },
        },
    }


class DshAdapterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmpdir.name)
        self.projcache = self.root / "sessions"
        self.projcache.mkdir()
        self.workspace = self.root / "workspace.json"
        self.workspace.write_text(
            json.dumps({"global": {"archivedSessionIds": []}}),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _write(self, payload: dict, *, name: str = "session-aaa.json", age_sec: float = 0.0) -> Path:
        path = self.projcache / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        when = time.time() - age_sec
        os.utime(path, (when, when))
        return path

    def test_running_open_turn(self) -> None:
        self._write(_projcache(turn_open=True, last_step_kind="start", pending_calls={"c1": 1}))
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(len(snapshot.tasks), 1)
        task = snapshot.tasks[0]
        self.assertEqual(task.source, "dsh")
        self.assertEqual(task.project, "/tmp/site")
        self.assertEqual(task.status, AgentStatus.RUNNING)
        self.assertFalse(task.stale)

    def test_ready_finished_turn(self) -> None:
        self._write(_projcache(turn_open=False, last_turn=3, last_step_kind="end"))
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.READY)
        self.assertEqual(snapshot.tasks[0].turn_id, "3")

    def test_waiting_on_user_question(self) -> None:
        self._write(
            _projcache(
                turn_open=True,
                active_questions=[{"id": "q1"}],
                pending_calls={"c1": 1},
            )
        )
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.WAITING)
        self.assertEqual(snapshot.tasks[0].activity, "待回答问题")

    def test_waiting_on_forge_change(self) -> None:
        self._write(_projcache(turn_open=True, pending_forge=[{"id": "f1"}]))
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.WAITING)

    def test_failed_attempt(self) -> None:
        self._write(_projcache(turn_open=False, failed_attempt=True, last_turn=2))
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.FAILED)

    def test_blank_session_ignored(self) -> None:
        self._write(
            _projcache(
                blank=True,
                turn_open=False,
                last_turn=None,
                last_step_kind=None,
                title=None,
            )
        )
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(snapshot.tasks, [])

    def test_stale_ready_is_dropped(self) -> None:
        old_ms = (time.time() - STALE_AFTER_SEC - 5) * 1000
        self._write(
            _projcache(turn_open=False, last_turn=1, last_message_ms=old_ms),
            age_sec=STALE_AFTER_SEC + 5,
        )
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(snapshot.tasks, [])

    def test_stale_running_is_kept(self) -> None:
        old_ms = (time.time() - STALE_AFTER_SEC - 5) * 1000
        self._write(
            _projcache(
                turn_open=True,
                last_step_kind="start",
                pending_calls={"c1": 1},
                last_message_ms=old_ms,
            ),
            age_sec=STALE_AFTER_SEC + 5,
        )
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(len(snapshot.tasks), 1)
        self.assertTrue(snapshot.tasks[0].stale)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.RUNNING)

    def test_archived_session_ignored(self) -> None:
        self.workspace.write_text(
            json.dumps({"global": {"archivedSessionIds": ["session-aaa"]}}),
            encoding="utf-8",
        )
        self._write(_projcache(turn_open=True, last_step_kind="start"))
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        self.assertEqual(snapshot.tasks, [])

    def test_model_selection_pending_overrides_last_used(self) -> None:
        payload = _projcache(turn_open=True, last_step_kind="start", pending_calls={"c1": 1})
        payload["record"]["rows"]["modelSelection"] = {
            "ver": 1,
            "seq": 1,
            "val": {
                "lastUsed": {
                    "model": "deepseek-chat",
                    "reasoningEffort": "low",
                },
                "pending": {
                    "model": "deepseek-flash",
                    "reasoningEffort": "high",
                    "fast": True,
                },
            },
        }
        self._write(payload)
        snapshot = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        )
        task = snapshot.tasks[0]
        self.assertEqual(task.model, "deepseek-flash")
        self.assertEqual(task.reasoning, "high")
        self.assertTrue(task.fast)

    def test_flash_model_counts_as_fast_without_flag(self) -> None:
        payload = _projcache(turn_open=True, last_step_kind="start", pending_calls={"c1": 1})
        payload["record"]["rows"]["modelSelection"] = {
            "ver": 1,
            "seq": 1,
            "val": {
                "lastUsed": {"model": "deepseek-flash", "reasoningEffort": "high"},
                "pending": None,
            },
        }
        self._write(payload)
        task = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        ).tasks[0]
        self.assertTrue(task.fast)

        payload["record"]["rows"]["modelSelection"]["val"]["lastUsed"]["model"] = "deepseek-chat"
        self._write(payload)
        task = read_dsh_status(
            time.time(),
            projcache_dir=self.projcache,
            workspace_path=self.workspace,
        ).tasks[0]
        self.assertFalse(task.fast)


if __name__ == "__main__":
    unittest.main()
