"""Read local Codex sessions to derive per-project agent status.

Codex (desktop / CLI) writes one JSONL "rollout" file per session under
``~/.codex/sessions/YYYY/MM/DD/``. Each line is one event. We replay the file
to find the *latest* turn state, then keep or drop it depending on freshness.

Three concerns are kept separate:

- **data staleness** — the file's mtime just annotates the snapshot. A stale
  RUNNING (long tool run, dropped connection) or WAITING (pending approval)
  is *kept* and marked ``stale``, never deleted for being old.
- **session closure** — Codex exposes no explicit "closed" event, so instead
  of guessing we keep unfinished states and only drop *terminal* states
  (READY / INTERRUPTED / FAILED) once they have gone stale.
- **acknowledged reminders** — handled by the store, not here.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from remilia.agent_state import CODEX_SOURCE, AgentTask
from remilia.state import AgentStatus

CODEX_SESSIONS_DIR = Path.home() / ".codex" / "sessions"

# Tool-call states that mean Codex is blocked waiting on the user (approval).
# Anything else — in_progress, awaiting_output, completed, … — is just "the
# tool is running" and must NOT be shown as a user wait.
_APPROVAL_TOOL_STATES = frozenset(
    {"awaiting_approval", "pending", "requires_action", "requires_user_input", "needs_user"}
)
# Defensive: tool names that are questions/plans regardless of their status.
# Codex currently only emits `exec`, so this mostly matters for future tools.
_WAITING_TOOL_NAMES = frozenset(
    {"askquestion", "askuserquestion", "createplan", "switchmode", "requesthitl"}
)
# turn_aborted reasons that mean a real failure rather than an interruption.
_FAILED_ABORT_REASONS = frozenset({"error", "failed"})

# A session whose file hasn't been written for this long is stale. Stale
# RUNNING / WAITING survive (see module docstring); stale terminal states
# (READY / INTERRUPTED / FAILED / UNKNOWN) are dropped as finished history.
STALE_AFTER_SEC = 180.0


@dataclass(frozen=True)
class CodexSnapshot:
    tasks: list[AgentTask]
    error: str = ""


def _first_line(text) -> str:
    if not text:
        return ""
    line = str(text).splitlines()[0] if str(text) else ""
    return line[:80]


def _is_subagent(session_meta: dict) -> bool:
    """Guardian-review / subagent sessions are internal, not user work."""
    source = session_meta.get("source")
    if isinstance(source, dict):
        return True
    thread_source = str(session_meta.get("thread_source") or "")
    if thread_source and thread_source != "user":
        return True
    return False


def _derive_session(path: Path, *, now: float, host: str) -> AgentTask | None:
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    age = now - mtime

    cwd = ""
    session_id = ""
    turn_id = ""
    status = AgentStatus.UNKNOWN
    activity = ""
    is_main = False
    pending_calls: set[str] = set()

    try:
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                payload = event.get("payload")
                if not isinstance(payload, dict):
                    continue
                etype = event.get("type")

                if etype == "session_meta":
                    if _is_subagent(payload):
                        return None
                    is_main = True
                    session_id = str(payload.get("session_id") or "") or session_id
                    cwd = str(payload.get("cwd") or "") or cwd
                    continue

                if etype == "event_msg":
                    ptype = payload.get("type")
                    if ptype == "task_started":
                        status = AgentStatus.RUNNING
                        turn_id = str(payload.get("turn_id") or "") or turn_id
                    elif ptype == "task_complete":
                        status = AgentStatus.READY
                        turn_id = str(payload.get("turn_id") or "") or turn_id
                        activity = _first_line(payload.get("last_agent_message"))
                    elif ptype == "turn_aborted":
                        reason = str(payload.get("reason") or "")
                        status = (
                            AgentStatus.FAILED
                            if reason in _FAILED_ABORT_REASONS
                            else AgentStatus.INTERRUPTED
                        )
                        turn_id = str(payload.get("turn_id") or "") or turn_id
                    continue

                if etype == "response_item":
                    ptype = payload.get("type")
                    if ptype == "custom_tool_call":
                        call_id = str(payload.get("call_id") or "")
                        tool_status = str(payload.get("status") or "")
                        name = str(payload.get("name") or "")
                        meta = payload.get("internal_chat_message_metadata_passthrough")
                        if isinstance(meta, dict) and meta.get("turn_id"):
                            turn_id = str(meta["turn_id"]) or turn_id
                        if tool_status in _APPROVAL_TOOL_STATES or name.lower() in _WAITING_TOOL_NAMES:
                            status = AgentStatus.WAITING
                            activity = "待确认"
                            if call_id:
                                pending_calls.add(call_id)
                        elif tool_status == "completed":
                            if call_id and call_id in pending_calls:
                                pending_calls.discard(call_id)
                                if not pending_calls:
                                    status = AgentStatus.RUNNING
                            elif status in (AgentStatus.UNKNOWN, AgentStatus.IDLE):
                                status = AgentStatus.RUNNING
                        else:
                            # in_progress / awaiting_output / … : active work,
                            # not a user wait. Keep running.
                            if status in (AgentStatus.UNKNOWN, AgentStatus.IDLE):
                                status = AgentStatus.RUNNING
                        continue
                    if ptype == "custom_tool_call_output":
                        call_id = str(payload.get("call_id") or "")
                        if call_id and call_id in pending_calls:
                            pending_calls.discard(call_id)
                            if not pending_calls:
                                status = AgentStatus.RUNNING
                        elif status in (AgentStatus.UNKNOWN, AgentStatus.IDLE):
                            status = AgentStatus.RUNNING
                        continue
    except OSError:
        return None

    if not is_main or not cwd:
        return None

    stale = False
    if age > STALE_AFTER_SEC:
        if status in (AgentStatus.RUNNING, AgentStatus.WAITING):
            stale = True
        else:
            # Finished / aborted / unknown a long time ago: stale history.
            return None

    return AgentTask(
        source=CODEX_SOURCE,
        host=host,
        project=cwd,
        project_label="",
        session_id=session_id,
        turn_id=turn_id,
        status=status,
        activity=activity,
        reason=activity,
        raw_state=status.name.lower(),
        updated_at=mtime,
        stale=stale,
    )


def read_codex_status(
    now: float,
    *,
    sessions_dir: Path = CODEX_SESSIONS_DIR,
    host: str = "local",
) -> CodexSnapshot:
    if not sessions_dir.is_dir():
        return CodexSnapshot(tasks=[])
    tasks: list[AgentTask] = []
    try:
        files = sorted(sessions_dir.glob("**/*.jsonl"))
    except OSError as exc:
        return CodexSnapshot(tasks=[], error=str(exc))
    for path in files:
        task = _derive_session(path, now=now, host=host)
        if task is not None:
            tasks.append(task)
    return CodexSnapshot(tasks=tasks)
