"""Tests for the local Cursor status.json adapter."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from remilia.cursor_adapter import STALE_AFTER_SEC, read_cursor_status
from remilia.state import AgentStatus


class CursorAdapterTest(unittest.TestCase):
    def _write(self, payload: dict) -> Path:
        handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump(payload, handle)
        handle.close()
        return Path(handle.name)

    def test_maps_cursor_states_without_inventing_ready(self) -> None:
        path = self._write(
            {
                "projects": {
                    "/tmp/app": {
                        "state": "working",
                        "activity": "Read foo",
                        "last_event_at": 100.0,
                    },
                    "/tmp/web": {
                        "state": "waiting",
                        "activity": "待确认",
                        "last_event_at": 101.0,
                    },
                    "/tmp/done": {
                        "state": "idle",
                        "activity": "完成",
                        "last_event_at": 102.0,
                    },
                    "/tmp/oops": {
                        "state": "error",
                        "activity": "命令失败",
                        "last_event_at": 103.0,
                    },
                }
            }
        )
        snapshot = read_cursor_status(
            path,
            now=100.0 + STALE_AFTER_SEC - 1,
            open_projects={"/tmp/app", "/tmp/web", "/tmp/done", "/tmp/oops"},
        )
        by_project = {task.project: task for task in snapshot.tasks}
        self.assertEqual(by_project["/tmp/app"].status, AgentStatus.RUNNING)
        self.assertFalse(by_project["/tmp/app"].stale)
        self.assertEqual(by_project["/tmp/web"].status, AgentStatus.WAITING)
        self.assertEqual(by_project["/tmp/done"].status, AgentStatus.IDLE)
        self.assertEqual(by_project["/tmp/oops"].status, AgentStatus.FAILED)
        self.assertEqual(by_project["/tmp/oops"].reason, "命令失败")

    def test_silence_marks_stale_not_idle(self) -> None:
        path = self._write(
            {
                "projects": {
                    "/tmp/app": {
                        "state": "working",
                        "activity": "思考中",
                        "last_event_at": 10.0,
                    }
                }
            }
        )
        snapshot = read_cursor_status(
            path, now=10.0 + STALE_AFTER_SEC + 5, open_projects={"/tmp/app"}
        )
        task = snapshot.tasks[0]
        self.assertEqual(task.status, AgentStatus.RUNNING)
        self.assertTrue(task.stale)

    def test_waiting_and_error_never_stale(self) -> None:
        path = self._write(
            {
                "projects": {
                    "/tmp/wait": {
                        "state": "waiting",
                        "activity": "待确认",
                        "last_event_at": 10.0,
                    },
                    "/tmp/oops": {
                        "state": "error",
                        "activity": "命令失败",
                        "last_event_at": 10.0,
                    },
                }
            }
        )
        snapshot = read_cursor_status(
            path,
            now=10.0 + STALE_AFTER_SEC + 5,
            open_projects={"/tmp/wait", "/tmp/oops"},
        )
        by_project = {task.project: task for task in snapshot.tasks}
        self.assertFalse(by_project["/tmp/wait"].stale)
        self.assertFalse(by_project["/tmp/oops"].stale)

    def test_closed_window_project_is_filtered(self) -> None:
        path = self._write(
            {
                "projects": {
                    "/tmp/open": {
                        "state": "waiting",
                        "activity": "待确认",
                        "last_event_at": 10.0,
                    },
                    "/tmp/closed": {
                        "state": "waiting",
                        "activity": "残留记录",
                        "last_event_at": 10.0,
                    },
                }
            }
        )
        snapshot = read_cursor_status(
            path, now=10.0, open_projects={"/tmp/open"}
        )
        self.assertEqual([task.project for task in snapshot.tasks], ["/tmp/open"])

    def test_empty_windows_filters_everything(self) -> None:
        path = self._write(
            {
                "projects": {
                    "/tmp/gone": {
                        "state": "error",
                        "activity": "残留",
                        "last_event_at": 10.0,
                    }
                }
            }
        )
        snapshot = read_cursor_status(path, now=10.0, open_projects=set())
        self.assertEqual(snapshot.tasks, [])

    def test_missing_file_is_empty_not_unknown_task(self) -> None:
        snapshot = read_cursor_status(Path("/tmp/does-not-exist-remilia.json"), now=1.0)
        self.assertFalse(snapshot.exists)
        self.assertEqual(snapshot.tasks, [])


if __name__ == "__main__":
    unittest.main()
