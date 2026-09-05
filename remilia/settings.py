"""Settings persistence and resource path resolution."""
from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path

log = logging.getLogger(__name__)

# remilia/settings.py -> project root is two levels up.
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def resource_dir() -> Path:
    """Dev directory, or PyInstaller .app resource directory."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return PROJECT_ROOT


def settings_dir() -> Path:
    """Writable settings directory (.app bundle is usually read-only)."""
    if getattr(sys, "frozen", False):
        path = Path.home() / "Library" / "Application Support" / "Remilia"
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.warning("Settings directory is not writable: %s", path)
        return path
    return PROJECT_ROOT


APP_DIR = resource_dir()
GIF_DIR = APP_DIR / "assets" / "gif"
PIC_DIR = APP_DIR / "assets" / "pics"
OFFSET_PATH = APP_DIR / "offsets.json"
SETTINGS_PATH = settings_dir() / "settings.json"


def load_json(path: Path, default):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, OSError, UnicodeError):
        log.warning("Could not parse %s; using defaults", path, exc_info=True)
        return default


def save_json(path: Path, data) -> bool:
    """Atomically replace the file to avoid a half-written JSON on crash."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except OSError:
        log.error("Could not save settings to %s", path, exc_info=True)
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        return False
