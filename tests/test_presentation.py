"""Tests for GIF / bubble selection."""
from __future__ import annotations

import unittest

from remilia.agent_state import AgentTask
from remilia.presentation import (
    choose_presentation,
    compose_bubble,
    hover_model_line,
    task_line,
)
from remilia.resources import DRAW_HOLD, IDLE
from remilia.state import AgentStatus, PetState


def _task(status: AgentStatus, **kwargs) -> AgentTask:
    defaults = dict(
        source="cursor",
        project="/tmp/site",
        project_label="网站项目",
        status=status,
        updated_at=1.0,
    )
    defaults.update(kwargs)
    return AgentTask(**defaults)


class PresentationTest(unittest.TestCase):
    def _choose(self, **kwargs):
        defaults = dict(
            dragging=False,
            current_gif=IDLE,
            local_state=PetState.IDLE,
            overlay_gif=None,
            focused=None,
            tasks=[],
            agent_owns_gif=False,
            persistent_gif=IDLE,
        )
        defaults.update(kwargs)
        return choose_presentation(**defaults)

    def test_running_uses_draw_gif_not_local_paint_flow(self) -> None:
        task = _task(AgentStatus.RUNNING)
        decision = self._choose(focused=task, tasks=[task])
        self.assertEqual(decision.gif, "draw_continuous.gif")
        self.assertTrue(decision.agent_owns_gif)
        self.assertFalse(decision.sticky_bubble)

    def test_click_overlay_then_restore_running(self) -> None:
        task = _task(AgentStatus.RUNNING)
        overlay = self._choose(
            overlay_gif="smug.gif",
            focused=task,
            tasks=[task],
            agent_owns_gif=True,
        )
        self.assertEqual(overlay.gif, "smug.gif")
        restored = self._choose(focused=task, tasks=[task], agent_owns_gif=True)
        self.assertEqual(restored.gif, "draw_continuous.gif")

    def test_real_drawing_keeps_paint_gif_then_returns_to_agent(self) -> None:
        task = _task(AgentStatus.RUNNING)
        painting = self._choose(
            current_gif="draw_intermittent.gif",
            local_state=PetState.DRAW_PAINT,
            focused=task,
            tasks=[task],
            agent_owns_gif=True,
        )
        self.assertEqual(painting.gif, "draw_intermittent.gif")
        done = self._choose(
            current_gif="draw_intermittent.gif",
            local_state=PetState.IDLE,
            focused=task,
            tasks=[task],
            agent_owns_gif=True,
        )
        self.assertEqual(done.gif, "draw_continuous.gif")

    def test_drawing_hold_not_overridden_by_agent(self) -> None:
        task = _task(AgentStatus.WAITING)
        decision = self._choose(
            current_gif=DRAW_HOLD,
            local_state=PetState.DRAW_HOLD,
            focused=task,
            tasks=[task],
        )
        self.assertEqual(decision.gif, DRAW_HOLD)
        self.assertTrue(decision.sticky_bubble)

    def test_dragging_keeps_current_gif(self) -> None:
        task = _task(AgentStatus.FAILED)
        decision = self._choose(
            dragging=True,
            current_gif="draw_continuous.gif",
            focused=task,
            tasks=[task],
            agent_owns_gif=True,
        )
        self.assertEqual(decision.gif, "draw_continuous.gif")
        self.assertTrue(decision.sticky_bubble)

    def test_idle_agent_does_not_stomp_double_click_expression(self) -> None:
        decision = self._choose(persistent_gif="smug.gif", agent_owns_gif=False)
        self.assertEqual(decision.gif, "smug.gif")

    def test_temporary_overlay_then_restore_idle(self) -> None:
        overlay = self._choose(overlay_gif="smug.gif")
        self.assertEqual(overlay.gif, "smug.gif")
        restored = self._choose(overlay_gif=None)
        self.assertEqual(restored.gif, IDLE)

    def test_drawing_finish_returns_to_idle_without_agent(self) -> None:
        painting = self._choose(
            current_gif="draw_intermittent.gif",
            local_state=PetState.DRAW_PAINT,
        )
        self.assertEqual(painting.gif, "draw_intermittent.gif")
        done = self._choose(
            current_gif="draw_intermittent.gif",
            local_state=PetState.IDLE,
        )
        self.assertEqual(done.gif, IDLE)

    def test_double_click_persists_across_click_reaction(self) -> None:
        reaction = self._choose(overlay_gif="think.gif", persistent_gif="smug.gif")
        self.assertEqual(reaction.gif, "think.gif")
        restored = self._choose(persistent_gif="smug.gif")
        self.assertEqual(restored.gif, "smug.gif")

    def test_stale_waiting_still_drives(self) -> None:
        task = _task(AgentStatus.WAITING, stale=True)
        self.assertTrue(task.drives_presentation())
        decision = self._choose(focused=task, tasks=[task])
        self.assertEqual(decision.gif, "expect.gif")

    def test_release_agent_returns_to_idle_gif(self) -> None:
        decision = self._choose(current_gif="draw_continuous.gif", agent_owns_gif=True)
        self.assertEqual(decision.gif, IDLE)
        self.assertFalse(decision.agent_owns_gif)

    def test_waiting_and_running_bubble_lists_both(self) -> None:
        waiting = _task(AgentStatus.WAITING, project_label="网站项目")
        running = _task(
            AgentStatus.RUNNING,
            source="codex",
            project="/tmp/remilia",
            project_label="小蕾米",
        )
        text, sticky = compose_bubble([waiting, running])
        self.assertTrue(sticky)
        self.assertEqual(text, "Cursor · 网站项目需要确认\nCodex · 小蕾米")

    def test_stale_running_keeps_draw_gif(self) -> None:
        task = _task(AgentStatus.RUNNING, stale=True)
        decision = self._choose(focused=task, tasks=[task])
        self.assertEqual(decision.gif, "draw_continuous.gif")
        self.assertTrue(decision.sticky_bubble)
        self.assertEqual(task_line(task), "Cursor · 网站项目状态待同步")

    def test_task_line_includes_model_effort_and_fast(self) -> None:
        fast = _task(
            AgentStatus.RUNNING,
            model="grok-4.7",
            reasoning="high",
            fast=True,
        )
        self.assertEqual(
            task_line(fast),
            "Cursor · 网站项目 · grok-4.7 高 ⚡️",
        )
        steady = _task(
            AgentStatus.RUNNING,
            model="grok-4.7",
            reasoning="xhigh",
            fast=False,
        )
        self.assertIn("极高", task_line(steady))
        self.assertNotIn("⚡️", task_line(steady))
        self.assertNotIn("闪电", task_line(steady))
        self.assertNotIn("推理", task_line(steady))
        self.assertNotIn("\n", task_line(fast))

    def test_hover_model_line_picks_newest(self) -> None:
        older = _task(AgentStatus.IDLE, model="composer-2", reasoning="medium", model_at=1)
        newer = _task(
            AgentStatus.IDLE,
            project="/tmp/other",
            project_label="另一个",
            model="grok-4.7",
            reasoning="low",
            fast=False,
            model_at=5,
        )
        self.assertEqual(hover_model_line([older, newer]), "grok-4.7 低")

    def test_acknowledged_ready_does_not_drive(self) -> None:
        task = _task(AgentStatus.READY, acknowledged=True)
        self.assertFalse(task.drives_presentation())
        decision = self._choose(focused=None, tasks=[task], agent_owns_gif=True)
        self.assertEqual(decision.gif, IDLE)


if __name__ == "__main__":
    unittest.main()
