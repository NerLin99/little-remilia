"""Read Cursor Agent Status's local status.json. No SSH, no GUI."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

from remilia.agent_state import CURSOR_SOURCE, AgentTask
from remilia.state import AgentStatus

STATUS_FILE = Path.home() / ".agent_traffic_light" / "status.json"
STATE_DB = (
    Path.home()
    / "Library"
    / "Application Support"
    / "Cursor"
    / "User"
    / "globalStorage"
    / "state.vscdb"
)
WORKSPACE_STORAGE = (
    Path.home()
    / "Library"
    / "Application Support"
    / "Cursor"
    / "User"
    / "workspaceStorage"
)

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


@dataclass(frozen=True)
class ModelInfo:
    """Model picker snapshot: name, reasoning effort, fast/lightning flag."""

    model: str = ""
    reasoning: str = ""
    fast: bool | None = None
    updated_at: float = 0.0


# (workspace root, directory mtime_ns) -> normalized folder -> workspace ids
_workspace_index_cache: tuple[str, int, dict[str, list[str]]] | None = None
# (db path, composer id) -> (lastUpdatedAt ms, parsed profile)
_composer_model_cache: dict[tuple[str, str], tuple[int, ModelInfo]] = {}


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


def _flag(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"1", "true", "yes", "on"}:
            return True
        if lowered in {"0", "false", "no", "off"}:
            return False
    return None


def model_info_from_config(config: object, *, updated_at: float = 0.0) -> ModelInfo:
    """Read Cursor composer ``modelConfig`` (model, reasoning, fast)."""
    if not isinstance(config, dict):
        return ModelInfo(updated_at=updated_at)
    model = ""
    reasoning = ""
    fast: bool | None = None
    selected = config.get("selectedModels")
    first = selected[0] if isinstance(selected, list) and selected else None
    if isinstance(first, dict):
        model = str(first.get("modelId") or "")
        params = first.get("parameters")
        if isinstance(params, list):
            for param in params:
                if not isinstance(param, dict):
                    continue
                pid = str(param.get("id") or "")
                value = param.get("value")
                if pid in {"reasoning_effort", "reasoningEffort", "effort"}:
                    reasoning = str(value or "")
                elif pid == "fast":
                    fast = _flag(value)
    if not model:
        model = str(config.get("modelName") or "")
    return ModelInfo(
        model=model, reasoning=reasoning, fast=fast, updated_at=updated_at
    )


def _workspace_index(root: Path) -> dict[str, list[str]]:
    global _workspace_index_cache
    try:
        stamp = root.stat().st_mtime_ns
    except OSError:
        return {}
    root_key = str(root)
    if (
        _workspace_index_cache is not None
        and _workspace_index_cache[0] == root_key
        and _workspace_index_cache[1] == stamp
    ):
        return _workspace_index_cache[2]

    index: dict[str, list[str]] = {}
    try:
        children = list(root.iterdir())
    except OSError:
        children = []
    for child in children:
        meta = child / "workspace.json"
        if not meta.is_file():
            continue
        try:
            raw = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        folder = raw.get("folder") or raw.get("workspace")
        norm = _norm_path(str(folder or ""))
        if norm:
            index.setdefault(norm, []).append(child.name)
    _workspace_index_cache = (root_key, stamp, index)
    return index


def _composer_model(
    connection: sqlite3.Connection,
    composer_id: str,
    updated_ms: int,
    *,
    db_path: Path,
) -> ModelInfo:
    cache_key = (str(db_path), composer_id)
    cached = _composer_model_cache.get(cache_key)
    if cached is not None and cached[0] == updated_ms:
        return cached[1]
    row = connection.execute(
        "SELECT value FROM cursorDiskKV WHERE key = ?",
        (f"composerData:{composer_id}",),
    ).fetchone()
    updated_at = updated_ms / 1000.0 if updated_ms > 1e12 else float(updated_ms)
    profile = ModelInfo(updated_at=updated_at)
    if row is not None:
        raw = row[0]
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except (UnicodeError, json.JSONDecodeError, ValueError, TypeError):
            payload = None
        if isinstance(payload, dict):
            profile = model_info_from_config(
                payload.get("modelConfig"), updated_at=updated_at
            )
    _composer_model_cache[cache_key] = (updated_ms, profile)
    return profile


def lookup_models(
    projects: list[str],
    *,
    db_path: Path = STATE_DB,
    workspace_root: Path = WORKSPACE_STORAGE,
) -> dict[str, ModelInfo]:
    """Map each project path to its newest composer model picker.

    Missing database or a closed workspace yields an empty ``ModelInfo`` for
    that project. Failures stay local so status polling still works.
    """
    found: dict[str, ModelInfo] = {project: ModelInfo() for project in projects}
    if not projects or not db_path.is_file():
        return found
    index = _workspace_index(workspace_root)
    wanted: dict[str, list[str]] = {}
    for project in projects:
        ids = index.get(_norm_path(project)) or []
        if ids:
            wanted[project] = ids
    if not wanted:
        return found
    try:
        connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=1)
    except sqlite3.Error:
        return found
    try:
        for project, workspace_ids in wanted.items():
            placeholders = ",".join("?" * len(workspace_ids))
            try:
                row = connection.execute(
                    f"""
                    SELECT composerId, lastUpdatedAt
                    FROM composerHeaders
                    WHERE workspaceId IN ({placeholders})
                      AND IFNULL(isSubagent, 0) = 0
                      AND IFNULL(isArchived, 0) = 0
                    ORDER BY lastUpdatedAt DESC
                    LIMIT 1
                    """,
                    workspace_ids,
                ).fetchone()
            except sqlite3.Error:
                continue
            if row is None:
                continue
            composer_id = str(row[0] or "")
            try:
                updated_ms = int(row[1] or 0)
            except (TypeError, ValueError):
                updated_ms = 0
            if not composer_id:
                continue
            try:
                found[project] = _composer_model(
                    connection, composer_id, updated_ms, db_path=db_path
                )
            except sqlite3.Error:
                continue
    finally:
        connection.close()
    return found


def read_cursor_status(
    path: Path = STATUS_FILE,
    *,
    now: float,
    host: str = "local",
    open_projects: set[str] | None = None,
    models: dict[str, ModelInfo] | None = None,
    db_path: Path = STATE_DB,
    workspace_root: Path = WORKSPACE_STORAGE,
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

    kept: list[tuple[str, dict]] = []
    for project, meta in projects.items():
        if not isinstance(project, str) or not isinstance(meta, dict):
            continue
        # Only follow projects whose window is still open. A closed window
        # leaves a stale waiting/error record behind; drop it here.
        if open_projects is not None and _norm_path(project) not in open_projects:
            continue
        kept.append((project, meta))

    if models is None:
        models = lookup_models(
            [project for project, _meta in kept],
            db_path=db_path,
            workspace_root=workspace_root,
        )

    tasks: list[AgentTask] = []
    for project, meta in kept:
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
        profile = models.get(project) or ModelInfo()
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
                model=profile.model,
                reasoning=profile.reasoning,
                fast=profile.fast,
                model_at=profile.updated_at,
            )
        )
    return CursorSnapshot(tasks=tasks, mtime=mtime, exists=True)
