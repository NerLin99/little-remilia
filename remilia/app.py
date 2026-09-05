"""Application entry point: assemble QApplication and the pet."""
from __future__ import annotations

import sys
import logging

from remilia.logging import configure_logging
from remilia.macos import configure_mac_accessory, ensure_qt_plugin_path
from remilia.resources import validate_resources

log = logging.getLogger(__name__)


def main() -> int:
    configure_logging()
    ensure_qt_plugin_path()

    # Qt imports must come after the plugin path is fixed (iCloud paths break it).
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    from remilia.pet_widget import RemiliaPet
    from remilia.settings import APP_DIR

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    configure_mac_accessory()

    resource_problems = validate_resources(APP_DIR)
    if resource_problems:
        detail = "\n".join(f"• {problem}" for problem in resource_problems)
        log.error("Resource validation failed:\n%s", detail)
        QMessageBox.critical(None, "资源不完整", f"小蕾米无法启动：\n\n{detail}")
        return 1

    pet = RemiliaPet()
    pet.show()
    QTimer.singleShot(0, lambda: pet._reassert_pin(bring_forward=True))
    return app.exec()
