"""Human-readable diagnostics for support reports."""
from __future__ import annotations

import platform
import sys

from remilia import __version__
from remilia.logging import log_file
from remilia.preferences import follow_mode_value, mapping_value
from remilia.resources import validate_resources
from remilia.settings import APP_DIR, SETTINGS_PATH, load_json


def diagnostic_text() -> str:
    problems = validate_resources(APP_DIR)
    resource_status = "正常" if not problems else "；".join(problems)
    settings = mapping_value(load_json(SETTINGS_PATH, {}))
    follow = follow_mode_value(settings.get("follow_mode")).value
    pinned = str(settings.get("pinned_project") or "") or "未固定"
    return "\n".join(
        (
            f"Remilia {__version__}",
            f"macOS: {platform.mac_ver()[0] or 'unknown'} ({platform.machine()})",
            f"Python: {platform.python_version()} ({sys.executable})",
            f"资源目录: {APP_DIR}",
            f"资源检查: {resource_status}",
            f"设置文件: {SETTINGS_PATH}",
            f"日志文件: {log_file()}",
            f"Agent 跟随: {follow}",
            f"固定项目: {pinned}",
        )
    )
