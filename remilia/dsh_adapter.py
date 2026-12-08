"""Read DeepSeek Harness (dsh) session status from the local projcache.

dsh keeps a projected snapshot per session at
``~/.dsh/storages/session_projcache/sessions/session-*.json``. That JSON is
plain text and already folds turn / tool / question state, so we do not need
to decompress ``session.v4.jsonl.zstd``.

Freshness rules match Codex:

- unfinished states (RUNNING / WAITING) stay visible when stale
- terminal states (READY / FAILED / INTERRUPTED) drop after ``STALE_AFTER_SEC``
- blank sessions with no turns are ignored
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from remilia.agent_state import DSH_SOURCE, AgentTask
from remilia.state import AgentStatus

DSH_HOME = Path.home() / ".dsh"
PROJCACHE_DIR = DSH_HOME / "storages" / "session_projcache" / "sessions"
WORKSPACE_FILE = DSH_HOME / "storages" / "workspace.json"

# Same window as Cursor / Codex: long tool runs stay annotated, finished
# history disappears.
STALE_AFTER_SEC = 180.0


@dataclass(frozen=True)
class DshSnapshot:
    tasks: list[AgentTask]
    error: str = ""


def _row_val(rows: dict, key: str, default=None):
    row = rows.get(key)
    if not isinstance(row, dict):
        return default
    return row.get("val", default)


def _label_for(path: str, title: str | None = None) -> str:
    if title:
        return str(title)
    trimmed = path.rstrip("/\\")
    if not trimmed:
        return "未知项目"
    if "/" in trimmed:
        return trimmed.rsplit("/", 1)[-1]
    if "\\" in trimmed:
        return trimmed.rsplit("\\", 1)[-1]
    return trimmed


def _first_line(text) -> str:
    if not text:
        return ""
    line = str(text).splitlines()[0]
    return line[:80]


def _ms_to_sec(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number > 1e12:
        return number / 1000.0
    return number


def _read_archived_session_ids(workspace_path: Path = WORKSPACE_FILE) -> set[str]:
    try:
        raw = json.loads(workspace_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError):
        return set()
    if not isinstance(raw, dict):
        return set()
    global_block = raw.get("global")
    if not isinstance(global_block, dict):
        return set()
    archived = global_block.get("archivedSessionIds") or []
    return {str(item) for item in archived if item}


def _active_questions(user_questions) -> list:
    if not isinstance(user_questions, dict):
        return []
    questions = user_questions.get("questions")
    if not isinstance(questions, dict):
        return []
    active = questions.get("active") or []
    return active if isinstance(active, list) else []


def _pending_forge(forge) -> list:
    if not isinstance(forge, dict):
        return []
    pending = forge.get("pending") or []
    return pending if isinstance(pending, list) else []


def _pending_action_proposals(action_cards) -> bool:
    if not isinstance(action_cards, dict):
        return False
    view = action_cards.get("view")
    if not isinstance(view, dict):
        return False
    proposals = view.get("proposals")
    if isinstance(proposals, dict) and proposals:
        return True
    pending_status = action_cards.get("pendingStatus")
    if isinstance(pending_status, dict) and pending_status:
        return True
    queued = action_cards.get("queued")
    return isinstance(queued, int) and queued > 0


def _derive_status(
    *,
    turn_open: bool,
    open_step,
    pending_calls: dict,
    last_step_boundary,
    active_questions: list,
    pending_forge: list,
    action_waiting: bool,
    goal_failure,
    failed_attempt: bool,
    ending,
    last_turn,
) -> AgentStatus | None:
    if active_questions or pending_forge or action_waiting:
        return AgentStatus.WAITING

    running = bool(
        turn_open
        or open_step
        or pending_calls
        or (
            isinstance(last_step_boundary, dict)
            and last_step_boundary.get("kind") == "start"
        )
    )
    if running:
        return AgentStatus.RUNNING

    if goal_failure or failed_attempt:
        return AgentStatus.FAILED

    if isinstance(ending, str) and ending:
        lowered = ending.lower()
        if "abort" in lowered or "cancel" in lowered or "interrupt" in lowered:
            return AgentStatus.INTERRUPTED
        if "error" in lowered or "fail" in lowered:
            return AgentStatus.FAILED

    if last_turn:
        return AgentStatus.READY

    # Blank / never-started sessions should not occupy the pet.
    return None


def _activity_text(
    *,
    status: AgentStatus,
    title,
    turn_outline,
    active_questions: list,
    pending_forge: list,
) -> str:
    if status is AgentStatus.WAITING:
        if active_questions:
            return "待回答问题"
        if pending_forge:
            return "待确认变更"
        return "待确认"
    if status is AgentStatus.RUNNING:
        return "工作中"
    if isinstance(title, str) and title.strip():
        return _first_line(title)
    if isinstance(turn_outline, dict):
        turns = turn_outline.get("turns") or []
        if isinstance(turns, list) and turns:
            last = turns[-1]
            if isinstance(last, dict):
                prompt = _first_line(last.get("prompt"))
                if prompt:
                    return prompt
    return status.name.lower()


def _model_from_selection(selection) -> tuple[str, str, bool | None]:
    """Current picker: a pending switch wins, otherwise the last used model."""
    if not isinstance(selection, dict):
        return "", "", None
    pending = selection.get("pending")
    last_used = selection.get("lastUsed")
    chosen = pending if isinstance(pending, dict) and pending.get("model") else last_used
    if not isinstance(chosen, dict):
        return "", "", None
    model = str(chosen.get("model") or "")
    reasoning = str(
        chosen.get("reasoningEffort") or chosen.get("reasoning_effort") or ""
    )
    fast = None
    if "fast" in chosen:
        fast = _flag(chosen.get("fast"))
    if fast is None and model:
        lowered = model.lower()
        fast = "flash" in lowered or "fast" in lowered
    return model, reasoning, fast


def _flag(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return None


def _derive_session(
    path: Path,
    *,
    now: float,
    host: str,
    archived: set[str],
) -> AgentTask | None:
    session_id = path.stem
    if session_id in archived:
        return None

    try:
        mtime = path.stat().st_mtime
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, TypeError):
        return None
    if not isinstance(raw, dict):
        return None

    record = raw.get("record")
    if not isinstance(record, dict):
        return None
    identity = record.get("identity")
    rows = record.get("rows")
    if not isinstance(identity, dict) or not isinstance(rows, dict):
        return None

    meta = _row_val(rows, "sessionListMetadata") or {}
    stats_preview = _row_val(rows, "sessionStats") or {}
    if (
        isinstance(meta, dict)
        and meta.get("blank")
        and isinstance(stats_preview, dict)
        and not stats_preview.get("turns")
        and not stats_preview.get("pendingCalls")
    ):
        return None

    cwd = str(
        _row_val(rows, "workingDirectory")
        or identity.get("cwd")
        or ""
    ).rstrip("/\\")
    if not cwd:
        return None

    approval = _row_val(rows, "approvalState") or {}
    stats = _row_val(rows, "sessionStats") or {}
    boundary = _row_val(rows, "turnBoundary") or {}
    user_questions = _row_val(rows, "userQuestions") or {}
    forge = _row_val(rows, "forgeChangeRequests") or {}
    action_cards = _row_val(rows, "actionCards") or {}
    goal = _row_val(rows, "goal") or {}
    continuation = _row_val(rows, "conversationContinuation") or {}
    time_context = _row_val(rows, "timeContext") or {}
    title = _row_val(rows, "title")
    turn_outline = _row_val(rows, "turnOutline") or {}
    model, reasoning, fast = _model_from_selection(_row_val(rows, "modelSelection"))

    turn_open = bool(isinstance(approval, dict) and approval.get("turnOpen"))
    open_step = stats.get("openStep") if isinstance(stats, dict) else None
    pending_calls = stats.get("pendingCalls") if isinstance(stats, dict) else {}
    if not isinstance(pending_calls, dict):
        pending_calls = {}
    last_step_boundary = (
        boundary.get("lastStepBoundary") if isinstance(boundary, dict) else None
    )
    last_turn = boundary.get("lastTurn") if isinstance(boundary, dict) else None
    if not last_turn and isinstance(stats, dict):
        last_turn = stats.get("lastTurn")

    active_questions = _active_questions(user_questions)
    pending_forge = _pending_forge(forge)
    action_waiting = _pending_action_proposals(action_cards)
    goal_failure = goal.get("failure") if isinstance(goal, dict) else None
    failed_attempt = bool(
        isinstance(continuation, dict) and continuation.get("failedAttempt")
    )
    ending = continuation.get("ending") if isinstance(continuation, dict) else None

    # Completely empty sessions never drive the pet.
    if (
        not turn_open
        and not open_step
        and not pending_calls
        and not active_questions
        and not pending_forge
        and not action_waiting
        and not goal_failure
        and not failed_attempt
        and not last_turn
    ):
        return None

    status = _derive_status(
        turn_open=turn_open,
        open_step=open_step,
        pending_calls=pending_calls,
        last_step_boundary=last_step_boundary,
        active_questions=active_questions,
        pending_forge=pending_forge,
        action_waiting=action_waiting,
        goal_failure=goal_failure,
        failed_attempt=failed_attempt,
        ending=ending,
        last_turn=last_turn,
    )
    if status is None:
        return None

    updated_at = _ms_to_sec(
        (time_context.get("lastMessageTime") if isinstance(time_context, dict) else 0)
        or 0
    )
    if updated_at <= 0:
        updated_at = mtime
    age = now - updated_at
    stale = False
    if age > STALE_AFTER_SEC:
        if status in (AgentStatus.RUNNING, AgentStatus.WAITING):
            stale = True
        else:
            return None

    activity = _activity_text(
        status=status,
        title=title,
        turn_outline=turn_outline,
        active_questions=active_questions,
        pending_forge=pending_forge,
    )
    project_label = _label_for(cwd)
    if isinstance(title, str) and title.strip():
        project_label = f"{project_label} · {_first_line(title)}"

    return AgentTask(
        source=DSH_SOURCE,
        host=host,
        project=cwd,
        project_label=project_label,
        session_id=session_id,
        turn_id=str(last_turn or ""),
        status=status,
        activity=activity,
        reason=activity,
        raw_state=status.name.lower(),
        updated_at=updated_at,
        stale=stale,
        model=model,
        reasoning=reasoning,
        fast=fast,
        model_at=updated_at if model or reasoning or fast is not None else 0.0,
    )


def read_dsh_status(
    now: float,
    *,
    projcache_dir: Path = PROJCACHE_DIR,
    workspace_path: Path = WORKSPACE_FILE,
    host: str = "local",
) -> DshSnapshot:
    if not projcache_dir.is_dir():
        return DshSnapshot(tasks=[])
    archived = _read_archived_session_ids(workspace_path)
    tasks: list[AgentTask] = []
    try:
        files = sorted(projcache_dir.glob("session-*.json"))
    except OSError as exc:
        return DshSnapshot(tasks=[], error=str(exc))
    for path in files:
        task = _derive_session(path, now=now, host=host, archived=archived)
        if task is not None:
            tasks.append(task)
    return DshSnapshot(tasks=tasks)
