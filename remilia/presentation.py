"""Choose GIF and bubble from local activity + agent status + temporary overlay."""
from __future__ import annotations

from dataclasses import dataclass

from remilia.agent_state import AgentTask
from remilia.resources import IDLE
from remilia.state import AgentStatus, PetState

AGENT_ANIMATIONS = {
    AgentStatus.IDLE: IDLE,
    AgentStatus.RUNNING: "draw_continuous.gif",
    AgentStatus.WAITING: "expect.gif",
    AgentStatus.READY: "smug.gif",
    AgentStatus.FAILED: "think.gif",
    AgentStatus.INTERRUPTED: "pen_idle.gif",
    AgentStatus.UNKNOWN: IDLE,
}

STATUS_PHRASES = {
    AgentStatus.IDLE: "待命",
    AgentStatus.RUNNING: "",
    AgentStatus.WAITING: "需要确认",
    AgentStatus.READY: "本轮回复已结束",
    AgentStatus.FAILED: "发生错误",
    AgentStatus.INTERRUPTED: "已中断",
    AgentStatus.UNKNOWN: "状态待同步",
}

URGENT_STATUSES = frozenset(
    {AgentStatus.WAITING, AgentStatus.FAILED, AgentStatus.READY}
)
STICKY_STATUSES = URGENT_STATUSES | {
    AgentStatus.INTERRUPTED,
    AgentStatus.UNKNOWN,
}
MAX_BUBBLE_LINES = 4


@dataclass(frozen=True)
class Presentation:
    gif: str
    bubble: str | None
    sticky_bubble: bool
    agent_owns_gif: bool


def is_urgent(task: AgentTask | None) -> bool:
    if task is None or not task.drives_presentation():
        return False
    return task.status in URGENT_STATUSES


def agent_gif(task: AgentTask) -> str:
    if task.stale and task.status is AgentStatus.RUNNING:
        return AGENT_ANIMATIONS[AgentStatus.RUNNING]
    return AGENT_ANIMATIONS.get(task.status, IDLE)


_REASONING_LABELS = {
    "none": "关闭",
    "minimal": "最低",
    "low": "低",
    "medium": "中",
    "high": "高",
    "xhigh": "极高",
    "extra-high": "极高",
    "extra_high": "极高",
    "max": "极高",
}


def reasoning_label(value: str) -> str:
    key = value.strip().lower().replace(" ", "")
    if not key:
        return ""
    return _REASONING_LABELS.get(key, value.strip())


def model_detail(task: AgentTask) -> str:
    """Model, reasoning strength, and whether fast/lightning is on."""
    parts: list[str] = []
    if task.model:
        parts.append(task.model)
    label = reasoning_label(task.reasoning)
    if label:
        parts.append(label)
    if task.fast is True:
        parts.append("⚡️")
    return " ".join(parts)


def hover_model_line(tasks: list[AgentTask]) -> str:
    """Newest model line, for hover when no agent status bubble is up."""
    best: AgentTask | None = None
    best_key: tuple | None = None
    for task in tasks:
        if not model_detail(task):
            continue
        key = (task.model_at, task.updated_at, task.key)
        if best is None or best_key is None or key > best_key:
            best = task
            best_key = key
    if best is None:
        return ""
    return model_detail(best)


def task_line(task: AgentTask) -> str:
    phrase = STATUS_PHRASES.get(task.status, "状态待同步")
    if task.stale:
        phrase = STATUS_PHRASES[AgentStatus.UNKNOWN]
    line = f"{task.source_label} · {task.display_name}{phrase}"
    detail = model_detail(task)
    if detail:
        return f"{line} · {detail}"
    return line


def compose_bubble(tasks: list[AgentTask]) -> tuple[str | None, bool]:
    lines: list[str] = []
    sticky = False
    ranked = sorted(
        (task for task in tasks if task.drives_presentation()),
        key=lambda task: (
            0 if task.status in URGENT_STATUSES else 1,
            task.status is not AgentStatus.WAITING,
            task.status is not AgentStatus.FAILED,
            -task.updated_at,
        ),
    )
    for task in ranked:
        if task.status in STICKY_STATUSES or task.stale:
            sticky = True
        lines.append(task_line(task))
        if len(lines) >= MAX_BUBBLE_LINES:
            break
    if not lines:
        return None, False
    return "\n".join(lines), sticky


def choose_presentation(
    *,
    dragging: bool,
    current_gif: str,
    local_state: PetState,
    overlay_gif: str | None,
    focused: AgentTask | None,
    tasks: list[AgentTask],
    agent_owns_gif: bool,
    persistent_gif: str = IDLE,
) -> Presentation:
    """Pick what to show. Drawing GIFs stay owned by the local paint flow.

    `current_gif` is whatever is on screen right now (used while dragging or
    busy); `persistent_gif` is the user's double-click selection (defaults to
    IDLE) and is only used once temporary overlays and drawing have ended.
    """
    bubble, sticky = compose_bubble(tasks)
    drives = focused is not None and focused.drives_presentation()

    if dragging:
        return Presentation(current_gif, bubble, sticky, agent_owns_gif)

    if local_state.is_busy:
        return Presentation(current_gif, bubble, sticky, drives)

    if overlay_gif:
        return Presentation(overlay_gif, bubble, sticky, drives)

    if drives:
        return Presentation(agent_gif(focused), bubble, sticky, True)

    gif = IDLE if agent_owns_gif else persistent_gif
    return Presentation(gif, bubble, sticky, False)
