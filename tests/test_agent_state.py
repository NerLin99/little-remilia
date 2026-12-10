"""Tests for unified agent task storage."""
from __future__ import annotations

import unittest

from remilia.agent_state import (
    CODEX_SOURCE,
    CURSOR_SOURCE,
    DSH_SOURCE,
    AgentStore,
    AgentTask,
)
from remilia.state import AgentStatus, FollowMode


def _task(**kwargs) -> AgentTask:
    defaults = dict(
        source=CURSOR_SOURCE,
        host="local",
        project="/tmp/a",
        session_id="",
        turn_id="",
        status=AgentStatus.RUNNING,
        updated_at=1.0,
    )
    defaults.update(kwargs)
    return AgentTask(**defaults)


class AgentStoreTest(unittest.TestCase):
    def test_waiting_beats_running_from_another_source(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.BOTH
        store.upsert(
            _task(source=CODEX_SOURCE, project="/tmp/b", status=AgentStatus.RUNNING)
        )
        store.upsert(_task(status=AgentStatus.WAITING, updated_at=0.5))
        focused = store.focused()
        self.assertIsNotNone(focused)
        self.assertEqual(focused.status, AgentStatus.WAITING)
        self.assertEqual(focused.source, CURSOR_SOURCE)

    def test_finished_session_does_not_overwrite_other_turn(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.BOTH
        store.upsert(
            _task(
                source=CODEX_SOURCE,
                session_id="s",
                turn_id="1",
                status=AgentStatus.RUNNING,
                updated_at=10.0,
            )
        )
        store.upsert(
            _task(
                source=CODEX_SOURCE,
                session_id="s",
                turn_id="2",
                status=AgentStatus.READY,
                updated_at=11.0,
            )
        )
        self.assertEqual(len(store.all_tasks()), 2)
        self.assertEqual(store.focused().turn_id, "1")
        self.assertEqual(store.focused().status, AgentStatus.RUNNING)
        self.assertTrue(
            all(task.status is not AgentStatus.READY for task in store.visible_tasks())
        )
        store.acknowledge_ready()
        self.assertEqual(store.focused().turn_id, "1")
        self.assertEqual(store.focused().status, AgentStatus.RUNNING)

    def test_replace_source_keeps_other_adapters(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.BOTH
        store.set_simulate(AgentStatus.RUNNING, now=1.0)
        store.replace_source(
            CURSOR_SOURCE,
            [_task(status=AgentStatus.WAITING, project="/tmp/site")],
        )
        store.replace_source(
            CURSOR_SOURCE,
            [_task(status=AgentStatus.RUNNING, project="/tmp/site")],
        )
        sources = {task.source for task in store.all_tasks()}
        self.assertIn("simulate", sources)
        cursor = next(task for task in store.all_tasks() if task.source == CURSOR_SOURCE)
        self.assertEqual(cursor.status, AgentStatus.RUNNING)

    def test_cursor_follow_shows_codex_thinking_in_open_project(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.CURSOR
        store.upsert(_task(project="/tmp/a", status=AgentStatus.IDLE))
        store.upsert(
            _task(
                source=CODEX_SOURCE,
                project="/tmp/a",
                session_id="codex",
                turn_id="think",
                status=AgentStatus.RUNNING,
                updated_at=5.0,
            )
        )
        store.upsert(
            _task(
                source=CODEX_SOURCE,
                project="/tmp/other",
                session_id="elsewhere",
                status=AgentStatus.RUNNING,
            )
        )
        focused = store.focused()
        self.assertIsNotNone(focused)
        self.assertEqual(focused.source, CODEX_SOURCE)
        self.assertEqual(focused.project, "/tmp/a")
        self.assertEqual(focused.turn_id, "think")

    def test_cursor_only_hides_codex_but_keeps_simulate(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.CURSOR
        store.upsert(
            _task(source=CODEX_SOURCE, status=AgentStatus.WAITING, project="/tmp/c")
        )
        store.upsert(_task(status=AgentStatus.RUNNING))
        store.set_simulate(AgentStatus.FAILED, now=3.0)
        focused = store.focused()
        self.assertEqual(focused.source, "simulate")
        self.assertEqual(focused.status, AgentStatus.FAILED)

    def test_dsh_only_hides_other_real_sources(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.DSH
        store.upsert(_task(status=AgentStatus.WAITING))
        store.upsert(
            _task(source=DSH_SOURCE, project="/tmp/dsh", status=AgentStatus.RUNNING)
        )
        focused = store.focused()
        self.assertIsNotNone(focused)
        self.assertEqual(focused.source, DSH_SOURCE)
        self.assertEqual(focused.status, AgentStatus.RUNNING)

    def test_pin_filters_real_projects(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.CURSOR
        store.upsert(_task(project="/tmp/a", status=AgentStatus.WAITING))
        store.upsert(_task(project="/tmp/b", status=AgentStatus.RUNNING, updated_at=9.0))
        store.pinned_project = "/tmp/b"
        focused = store.focused()
        self.assertEqual(focused.project, "/tmp/b")
        self.assertEqual(focused.status, AgentStatus.RUNNING)

    def test_follow_off_hides_real_sources(self) -> None:
        store = AgentStore()
        store.follow = FollowMode.OFF
        store.upsert(_task(status=AgentStatus.WAITING))
        self.assertIsNone(store.focused())
        store.set_simulate(AgentStatus.RUNNING, now=1.0)
        self.assertEqual(store.focused().source, "simulate")


if __name__ == "__main__":
    unittest.main()
