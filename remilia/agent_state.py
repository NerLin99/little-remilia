"""Unified multi-source agent task store.

Tasks are keyed by source + host + project + session + turn so that one
finished turn cannot overwrite another still-running task. Cursor's current
hook is project-level (empty session/turn); Codex can fill those later.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from remilia.state import AgentStatus, FollowMode

SIMULATE_SOURCE = "simulate"
CURSOR_SOURCE = "cursor"
CODEX_SOURCE = "codex"
DSH_SOURCE = "dsh"

# User attention first, then work in progress. A finished turn must not
# cover a newer thinking/running turn. IDLE never wins focus.
FOCUS_PRIORITY = {
    AgentStatus.WAITING: 0,
    AgentStatus.FAILED: 1,
    AgentStatus.RUNNING: 2,
    AgentStatus.READY: 3,
    AgentStatus.INTERRUPTED: 4,
    AgentStatus.UNKNOWN: 5,
    AgentStatus.IDLE: 6,
}

SOURCE_LABELS = {
    CURSOR_SOURCE: "Cursor",
    CODEX_SOURCE: "Codex",
    DSH_SOURCE: "DSH",
    SIMULATE_SOURCE: "模拟",
}


def task_key(
    source: str,
    host: str = "local",
    project: str = "",
    session_id: str = "",
    turn_id: str = "",
) -> str:
    return "|".join((source, host, project, session_id, turn_id))


@dataclass
class AgentTask:
    source: str
    host: str = "local"
    project: str = ""
    project_label: str = ""
    session_id: str = ""
    turn_id: str = ""
    status: AgentStatus = AgentStatus.UNKNOWN
    activity: str = ""
    reason: str = ""
    raw_state: str = ""
    updated_at: float = 0.0
    stale: bool = False
    acknowledged: bool = False
    # Current model picker for this task, when the source exposes it.
    model: str = ""
    reasoning: str = ""
    fast: bool | None = None
    model_at: float = 0.0

    @property
    def key(self) -> str:
        return task_key(
            self.source, self.host, self.project, self.session_id, self.turn_id
        )

    @property
    def display_name(self) -> str:
        if self.project_label:
            return self.project_label
        path = self.project.rstrip("/\\")
        if not path:
            return "未知项目"
        if "/" in path:
            return path.rsplit("/", 1)[-1]
        if "\\" in path:
            return path.rsplit("\\", 1)[-1]
        return path

    @property
    def source_label(self) -> str:
        return SOURCE_LABELS.get(self.source, self.source)

    def drives_presentation(self) -> bool:
        if self.status is AgentStatus.IDLE:
            return False
        if self.status is AgentStatus.READY and self.acknowledged:
            return False
        # Staleness is only an annotation ("state may be out of sync") and
        # never hides a task. Whether a project/session is still open is
        # decided by the adapters (Cursor filters by open windows; Codex drops
        # only stale *terminal* states), so a genuine waiting/error reminder
        # stays visible until the project is actually closed.
        return True


class AgentStore:
    def __init__(self) -> None:
        self._tasks: dict[str, AgentTask] = {}
        self.follow = FollowMode.CURSOR
        self.pinned_project = ""

    def get(self, key: str) -> AgentTask | None:
        return self._tasks.get(key)

    def all_tasks(self) -> list[AgentTask]:
        return list(self._tasks.values())

    def upsert(self, task: AgentTask) -> AgentTask:
        previous = self._tasks.get(task.key)
        if previous is not None and previous.acknowledged and task.status is AgentStatus.READY:
            task = replace(task, acknowledged=True)
        self._tasks[task.key] = task
        return task

    def remove(self, key: str) -> None:
        self._tasks.pop(key, None)

    def replace_source(self, source: str, tasks: list[AgentTask]) -> None:
        """Replace every task from one adapter; keep other sources intact."""
        incoming = {task.key: task for task in tasks if task.source == source}
        for key, existing in list(self._tasks.items()):
            if existing.source != source:
                continue
            replacement = incoming.pop(key, None)
            if replacement is None:
                del self._tasks[key]
                continue
            if existing.acknowledged and replacement.status is AgentStatus.READY:
                replacement = replace(replacement, acknowledged=True)
            self._tasks[key] = replacement
        for task in incoming.values():
            self._tasks[task.key] = task

    def visible_tasks(self) -> list[AgentTask]:
        visible = [task for task in self._tasks.values() if self._is_visible(task)]
        # A project that is thinking again should not keep showing the
        # previous turn's "please view" reminder.
        running_projects = {
            task.project for task in visible if task.status is AgentStatus.RUNNING and task.project
        }
        if not running_projects:
            return visible
        return [
            task
            for task in visible
            if not (
                task.status is AgentStatus.READY and task.project in running_projects
            )
        ]

    def focused(self) -> AgentTask | None:
        candidates = [task for task in self.visible_tasks() if task.drives_presentation()]
        if not candidates:
            return None
        return min(
            candidates,
            key=lambda task: (
                FOCUS_PRIORITY.get(task.status, 9),
                -task.updated_at,
                task.key,
            ),
        )

    def acknowledge_ready(self, key: str | None = None) -> bool:
        """Mark a READY turn as viewed. First version is local-only."""
        task = self.get(key) if key else self.focused()
        if task is None or task.status is not AgentStatus.READY:
            if key is None:
                for candidate in self.visible_tasks():
                    if candidate.status is AgentStatus.READY and not candidate.acknowledged:
                        task = candidate
                        break
            if task is None or task.status is not AgentStatus.READY:
                return False
        self._tasks[task.key] = replace(task, acknowledged=True)
        return True

    def set_simulate(
        self,
        status: AgentStatus,
        *,
        activity: str = "",
        reason: str = "menu",
        now: float = 0.0,
        stale: bool = False,
    ) -> AgentTask:
        task = AgentTask(
            source=SIMULATE_SOURCE,
            host="local",
            project="simulate",
            project_label="模拟任务",
            session_id="sim",
            turn_id="1",
            status=status,
            activity=activity,
            reason=reason,
            raw_state=status.name.lower(),
            updated_at=now,
            stale=stale,
        )
        return self.upsert(task)

    def clear_simulate(self) -> None:
        for key, task in list(self._tasks.items()):
            if task.source == SIMULATE_SOURCE:
                del self._tasks[key]

    def project_choices(self) -> list[tuple[str, str]]:
        seen: dict[str, str] = {}
        for task in self._tasks.values():
            if task.source == SIMULATE_SOURCE or not task.project:
                continue
            seen.setdefault(task.project, task.display_name)
        return sorted(seen.items(), key=lambda item: item[1].casefold())

    def source_signature(self, source: str) -> tuple:
        rows = []
        for task in self._tasks.values():
            if task.source != source:
                continue
            rows.append(
                (
                    task.key,
                    task.status,
                    task.stale,
                    task.acknowledged,
                    task.activity,
                    task.reason,
                    round(task.updated_at, 3),
                    task.model,
                    task.reasoning,
                    task.fast,
                    round(task.model_at, 3),
                )
            )
        return tuple(sorted(rows))

    def _is_visible(self, task: AgentTask) -> bool:
        if task.source == SIMULATE_SOURCE:
            return True
        if self.follow is FollowMode.OFF:
            return False
        if self.follow is FollowMode.CURSOR and task.source != CURSOR_SOURCE:
            # Codex running inside an open Cursor window does not update
            # status.json while it is only thinking. Follow that session too.
            if task.source != CODEX_SOURCE or not self._cursor_has_project(task.project):
                return False
        if self.follow is FollowMode.CODEX and task.source != CODEX_SOURCE:
            return False
        if self.follow is FollowMode.DSH and task.source != DSH_SOURCE:
            return False
        if self.pinned_project and task.project != self.pinned_project:
            return False
        return True

    def _cursor_has_project(self, project: str) -> bool:
        if not project:
            return False
        return any(
            task.source == CURSOR_SOURCE and task.project == project
            for task in self._tasks.values()
        )
