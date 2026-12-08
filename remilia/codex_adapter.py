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
CODEX_CONFIG = Path.home() / ".codex" / "config.toml"
CODEX_STATE = Path.home() / ".codex" / ".codex-global-state.json"

_FAST_TIERS = frozenset({"fast", "priority", "lightning", "flash"})
# (config mtime, state mtime) -> parsed defaults
_defaults_cache: tuple[tuple[float, float], "CodexModelDefaults"] | None = None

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


@dataclass(frozen=True)
class CodexModelDefaults:
    """Account-level picker used when a session does not record its own."""

    model: str = ""
    reasoning: str = ""
    fast: bool | None = None


def _toml_string(raw: str) -> str:
    text = raw.strip().strip(",")
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}:
        return text[1:-1]
    return text


def _tier_is_fast(value: object) -> bool | None:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if not lowered or lowered in {"null", "none", "off", "false", "standard", "default"}:
            return False
        if lowered in _FAST_TIERS or "fast" in lowered or "priority" in lowered:
            return True
        return False
    return None


def _config_model(path: Path) -> tuple[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return "", ""
    model = ""
    reasoning = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("["):
            break
        if stripped.startswith("model_reasoning_effort"):
            reasoning = _toml_string(stripped.split("=", 1)[1])
        elif stripped.startswith("model"):
            model = _toml_string(stripped.split("=", 1)[1])
    return model, reasoning


def _find_picker(value: object) -> dict | None:
    if isinstance(value, dict):
        recent = value.get("composer-recent-model-configurations-v1")
        if isinstance(recent, list):
            for item in recent:
                if isinstance(item, dict) and item.get("model"):
                    return item
        for child in value.values():
            found = _find_picker(child)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_picker(child)
            if found is not None:
                return found
    return None


def load_codex_model_defaults(
    config_path: Path = CODEX_CONFIG,
    state_path: Path = CODEX_STATE,
) -> CodexModelDefaults:
    """Current Codex model, reasoning effort, and fast/priority tier."""
    global _defaults_cache
    try:
        config_mtime = config_path.stat().st_mtime if config_path.is_file() else -1.0
    except OSError:
        config_mtime = -1.0
    try:
        state_mtime = state_path.stat().st_mtime if state_path.is_file() else -1.0
    except OSError:
        state_mtime = -1.0
    stamp = (str(config_path), config_mtime, str(state_path), state_mtime)
    if _defaults_cache is not None and _defaults_cache[0] == stamp:
        return _defaults_cache[1]

    model, reasoning = _config_model(config_path)
    fast: bool | None = None
    if state_path.is_file():
        try:
            raw = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            raw = None
        picker = _find_picker(raw)
        if isinstance(picker, dict):
            if picker.get("model"):
                model = str(picker["model"])
            effort = picker.get("reasoningEffort") or picker.get("reasoning_effort")
            if effort:
                reasoning = str(effort)
            if "serviceTier" in picker or "service_tier" in picker:
                fast = _tier_is_fast(picker.get("serviceTier", picker.get("service_tier")))
    defaults = CodexModelDefaults(model=model, reasoning=reasoning, fast=fast)
    _defaults_cache = (stamp, defaults)
    return defaults


def _apply_thread_settings(
    settings: dict, model: str, reasoning: str, fast: bool | None
) -> tuple[str, str, bool | None]:
    if settings.get("model"):
        model = str(settings["model"])
    for key in ("reasoning_effort", "model_reasoning_effort", "reasoningEffort"):
        if settings.get(key):
            reasoning = str(settings[key])
    for key in ("serviceTier", "service_tier"):
        if key in settings:
            fast = _tier_is_fast(settings.get(key))
    collab = settings.get("collaboration_mode")
    if isinstance(collab, dict):
        inner = collab.get("settings")
        if isinstance(inner, dict):
            if inner.get("model"):
                model = str(inner["model"])
            if inner.get("reasoning_effort") or inner.get("reasoningEffort"):
                reasoning = str(inner.get("reasoning_effort") or inner.get("reasoningEffort"))
            if "serviceTier" in inner or "service_tier" in inner:
                fast = _tier_is_fast(inner.get("serviceTier", inner.get("service_tier")))
    return model, reasoning, fast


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


def _derive_session(
    path: Path,
    *,
    now: float,
    host: str,
    defaults: CodexModelDefaults,
) -> AgentTask | None:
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
    model = ""
    reasoning = ""
    fast: bool | None = None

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
                    if ptype == "thread_settings_applied":
                        settings = payload.get("thread_settings")
                        if isinstance(settings, dict):
                            model, reasoning, fast = _apply_thread_settings(
                                settings, model, reasoning, fast
                            )
                        continue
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

    if not model:
        model = defaults.model
    if not reasoning:
        reasoning = defaults.reasoning
    if fast is None:
        fast = defaults.fast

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
        model=model,
        reasoning=reasoning,
        fast=fast,
        model_at=mtime if model or reasoning or fast is not None else 0.0,
    )


def read_codex_status(
    now: float,
    *,
    sessions_dir: Path = CODEX_SESSIONS_DIR,
    host: str = "local",
    model_defaults: CodexModelDefaults | None = None,
    config_path: Path = CODEX_CONFIG,
    state_path: Path = CODEX_STATE,
) -> CodexSnapshot:
    if not sessions_dir.is_dir():
        return CodexSnapshot(tasks=[])
    if model_defaults is None:
        model_defaults = load_codex_model_defaults(config_path, state_path)
    tasks: list[AgentTask] = []
    try:
        files = sorted(sessions_dir.glob("**/*.jsonl"))
    except OSError as exc:
        return CodexSnapshot(tasks=[], error=str(exc))
    for path in files:
        task = _derive_session(path, now=now, host=host, defaults=model_defaults)
        if task is not None:
            tasks.append(task)
    return CodexSnapshot(tasks=tasks)
