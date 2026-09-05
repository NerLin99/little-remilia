"""Human-readable diagnostics for support reports."""
from __future__ import annotations

import platform
import sys

from remilia import __version__
from remilia.logging import log_file
from remilia.resources import validate_resources
from remilia.settings import APP_DIR, SETTINGS_PATH


def diagnostic_text() -> str:
    problems = validate_resources(APP_DIR)
    resource_status = "正常" if not problems else "；".join(problems)
    return "\n".join(
        (
            f"Remilia {__version__}",
            f"macOS: {platform.mac_ver()[0] or 'unknown'} ({platform.machine()})",
            f"Python: {platform.python_version()} ({sys.executable})",
            f"资源目录: {APP_DIR}",
            f"资源检查: {resource_status}",
            f"设置文件: {SETTINGS_PATH}",
            f"日志文件: {log_file()}",
        )
    )
