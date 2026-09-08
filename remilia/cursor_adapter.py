"""Read Cursor Agent Status's local status.json. No SSH, no GUI."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from remilia.agent_state import CURSOR_SOURCE, AgentTask
from remilia.state import AgentStatus

STATUS_FILE = Path.home() / ".agent_traffic_light" / "status.json"

# Cursor writes the currently-open windows here; closing a window removes it
# from this list immediately. This is the *independent* signal for "project
# closed" — the status.json written by the hook keeps stale per-project
# records around after a window closes, so we must filter against this list.
STORAGE_JSON = Path.home() / "Library" / "Application Support" / "Cursor" / "User" / "globalStorage" / "storage.json"

# A RUNNING project whose last event is this old is only annotated (the agent
# may still be silently thinking). waiting/error are never marked stale: they
# are "needs attention" signals that must stay until the project is closed.
STALE_AFTER_SEC = 180.0

CURSOR_STATUS_MAP = {
    "working": AgentStatus.RUNNING,
    "waiting": AgentStatus.WAITING,
    "error": AgentStatus.FAILED,
    "idle": AgentStatus.IDLE,
}


@dataclass(frozen=True)
class CursorSnapshot:
    tasks: list[AgentTask]
    mtime: float | None
    exists: bool
    error: str = ""


def _label_for(path: str) -> str:
    trimmed = path.rstrip("/\\")
    if not trimmed:
        return path or "未知项目"
    if "/" in trimmed:
        return trimmed.rsplit("/", 1)[-1]
    if "\\" in trimmed:
        return trimmed.rsplit("\\", 1)[-1]
    return trimmed


def _norm_path(value: str) -> str:
    """Normalize a project path / URI so status.json keys match window URIs."""
    if not value:
        return ""
    if value.startswith("file://"):
        value = unquote(value[len("file://"):])
    return value.rstrip("/\\")


def read_open_cursor_projects(
    storage_path: Path = STORAGE_JSON,
) -> set[str] | None:
    """Return the set of normalized paths of currently-open Cursor windows.

    Returns ``None`` when storage.json can't be read (caller should not
    filter); returns an empty set when Cursor has no open windows (caller
    should filter everything out — the status.json records are all leftovers).
    """
    try:
        raw = json.loads(storage_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None

    open_paths: set[str] = set()

    def add(uri: object) -> None:
        if isinstance(uri, str) and uri:
            norm = _norm_path(uri)
            if norm:
                open_paths.add(norm)

    backup = raw.get("backupWorkspaces")
    if isinstance(backup, dict):
        for entry in backup.get("folders") or []:
            if isinstance(entry, dict):
                add(entry.get("folderUri"))
        for entry in backup.get("workspaces") or []:
            if isinstance(entry, dict):
                add(entry.get("workspaceUri") or entry.get("configURI"))

    # backup 为空时退回 windowsState（例如刚启动、备份还没写上）
    if not open_paths:
        ws = raw.get("windowsState")
        if isinstance(ws, dict):
            for win in ws.get("openedWindows") or []:
                if not isinstance(win, dict):
                    continue
                ident = win.get("workspaceIdentifier")
                add(win.get("folder"))
                if isinstance(ident, dict):
                    add(ident.get("configURI"))

    return open_paths


def read_cursor_status(
    path: Path = STATUS_FILE,
    *,
    now: float,
    host: str = "local",
    open_projects: set[str] | None = None,
) -> CursorSnapshot:
    if not path.is_file():
        return CursorSnapshot(tasks=[], mtime=None, exists=False)
    try:
        mtime = path.stat().st_mtime
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        return CursorSnapshot(
            tasks=[], mtime=None, exists=True, error=str(exc)
        )

    projects = raw.get("projects") if isinstance(raw, dict) else None
    if not isinstance(projects, dict):
        return CursorSnapshot(tasks=[], mtime=mtime, exists=True, error="missing projects")

    if open_projects is None:
        open_projects = read_open_cursor_projects()

    tasks: list[AgentTask] = []
    for project, meta in projects.items():
        if not isinstance(project, str) or not isinstance(meta, dict):
            continue
        # Only follow projects whose window is still open. A closed window
        # leaves a stale waiting/error record behind; drop it here.
        if open_projects is not None and _norm_path(project) not in open_projects:
            continue
        raw_state = str(meta.get("state") or "idle")
        status = CURSOR_STATUS_MAP.get(raw_state, AgentStatus.UNKNOWN)
        activity = str(meta.get("activity") or "")
        last_event_at = float(meta.get("last_event_at") or meta.get("last_tool_at") or 0.0)
        # Only RUNNING can be "silently thinking" for a long time. waiting /
        # error are attention signals and are never marked stale.
        stale = False
        if (
            status is AgentStatus.RUNNING
            and last_event_at > 0
            and (now - last_event_at) > STALE_AFTER_SEC
        ):
            stale = True
        tasks.append(
            AgentTask(
                source=CURSOR_SOURCE,
                host=host,
                project=project,
                project_label=_label_for(project),
                status=status,
                activity=activity,
                reason=activity or raw_state,
                raw_state=raw_state,
                updated_at=last_event_at or now,
                stale=stale,
            )
        )
    return CursorSnapshot(tasks=tasks, mtime=mtime, exists=True)
