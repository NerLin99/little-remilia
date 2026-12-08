"""Tests for the local Codex session JSONL adapter."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from remilia.codex_adapter import (
    STALE_AFTER_SEC,
    CodexModelDefaults,
    read_codex_status,
)
from remilia.state import AgentStatus


def _event(etype: str, payload: dict) -> dict:
    return {"timestamp": "2026-09-08T00:00:00.000Z", "type": etype, "payload": payload}


class CodexAdapterTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.sessions_dir = Path(self.tmpdir.name)

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def _write(self, lines: list[dict], *, age_sec: float = 0.0) -> Path:
        path = self.sessions_dir / f"rollout-{len(list(self.sessions_dir.iterdir()))}.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for line in lines:
                handle.write(json.dumps(line) + "\n")
        os.utime(path, (time.time() - age_sec, time.time() - age_sec))
        return path

    def _session(self, *events: dict, cwd: str = "/tmp/site", sid: str = "s-1") -> list[dict]:
        meta = _event("session_meta", {"session_id": sid, "cwd": cwd, "thread_source": "user"})
        return [meta, *events]

    def _tool(self, status: str, call_id: str = "call-1") -> dict:
        return _event(
            "response_item",
            {
                "type": "custom_tool_call",
                "status": status,
                "call_id": call_id,
                "name": "exec",
            },
        )

    def test_running_session(self) -> None:
        self._write(
            self._session(_event("event_msg", {"type": "task_started", "turn_id": "t1"}))
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(len(snapshot.tasks), 1)
        task = snapshot.tasks[0]
        self.assertEqual(task.source, "codex")
        self.assertEqual(task.project, "/tmp/site")
        self.assertEqual(task.status, AgentStatus.RUNNING)
        self.assertFalse(task.stale)

    def test_task_complete_is_ready(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                _event(
                    "event_msg",
                    {
                        "type": "task_complete",
                        "turn_id": "t1",
                        "last_agent_message": "完成了",
                    },
                ),
            )
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.READY)
        self.assertEqual(snapshot.tasks[0].turn_id, "t1")

    def test_turn_aborted_is_interrupted(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                _event(
                    "event_msg",
                    {"type": "turn_aborted", "turn_id": "t1", "reason": "interrupted"},
                ),
            )
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.INTERRUPTED)

    def test_approval_tool_call_is_waiting(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                self._tool("awaiting_approval"),
            )
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.WAITING)

    def test_in_progress_tool_call_stays_running(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                self._tool("in_progress"),
                self._tool("awaiting_output", call_id="call-2"),
            )
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.RUNNING)

    def test_tool_output_restores_running(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                self._tool("awaiting_approval", call_id="call-1"),
                _event(
                    "response_item",
                    {"type": "custom_tool_call_output", "call_id": "call-1"},
                ),
            )
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.RUNNING)

    def test_completed_call_restores_after_approval(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                self._tool("awaiting_approval", call_id="call-1"),
                self._tool("completed", call_id="call-1"),
            )
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.RUNNING)

    def test_stale_running_is_kept(self) -> None:
        self._write(
            self._session(_event("event_msg", {"type": "task_started", "turn_id": "t1"})),
            age_sec=STALE_AFTER_SEC + 10,
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(len(snapshot.tasks), 1)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.RUNNING)
        self.assertTrue(snapshot.tasks[0].stale)

    def test_stale_waiting_is_kept(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                self._tool("awaiting_approval"),
            ),
            age_sec=STALE_AFTER_SEC + 10,
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(len(snapshot.tasks), 1)
        self.assertEqual(snapshot.tasks[0].status, AgentStatus.WAITING)
        self.assertTrue(snapshot.tasks[0].stale)

    def test_stale_terminal_state_is_dropped(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                _event(
                    "event_msg",
                    {"type": "task_complete", "turn_id": "t1", "last_agent_message": "x"},
                ),
            ),
            age_sec=STALE_AFTER_SEC + 10,
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks, [])

    def test_subagent_session_is_dropped(self) -> None:
        self._write(
            [
                _event(
                    "session_meta",
                    {
                        "session_id": "s-1",
                        "cwd": "/tmp/site",
                        "source": {"subagent": {"other": "guardian"}},
                        "thread_source": "guardian_review",
                    },
                ),
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
            ]
        )
        snapshot = read_codex_status(time.time(), sessions_dir=self.sessions_dir)
        self.assertEqual(snapshot.tasks, [])

    def test_thread_settings_model_effort_and_fast(self) -> None:
        self._write(
            self._session(
                _event("event_msg", {"type": "task_started", "turn_id": "t1"}),
                _event(
                    "event_msg",
                    {
                        "type": "thread_settings_applied",
                        "thread_settings": {
                            "model": "gpt-6-astra",
                            "serviceTier": "priority",
                            "collaboration_mode": {
                                "mode": "default",
                                "settings": {
                                    "model": "gpt-6-astra",
                                    "reasoning_effort": "high",
                                },
                            },
                        },
                    },
                ),
            )
        )
        snapshot = read_codex_status(
            time.time(),
            sessions_dir=self.sessions_dir,
            model_defaults=CodexModelDefaults("other", "low", False),
        )
        task = snapshot.tasks[0]
        self.assertEqual(task.model, "gpt-6-astra")
        self.assertEqual(task.reasoning, "high")
        self.assertTrue(task.fast)

    def test_missing_session_model_uses_defaults(self) -> None:
        self._write(self._session(_event("event_msg", {"type": "task_started", "turn_id": "t1"})))
        snapshot = read_codex_status(
            time.time(),
            sessions_dir=self.sessions_dir,
            model_defaults=CodexModelDefaults("gpt-6-astra", "medium", False),
        )
        task = snapshot.tasks[0]
        self.assertEqual(task.model, "gpt-6-astra")
        self.assertEqual(task.reasoning, "medium")
        self.assertFalse(task.fast)


if __name__ == "__main__":
    unittest.main()
