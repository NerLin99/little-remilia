"""Application entry point: assemble QApplication and the pet."""
from __future__ import annotations

import sys

from remilia.logging import configure_logging
from remilia.macos import configure_mac_accessory, ensure_qt_plugin_path


def main() -> int:
    configure_logging()
    ensure_qt_plugin_path()

    # Qt imports must come after the plugin path is fixed (iCloud paths break it).
    from PySide6.QtCore import QTimer, Qt
    from PySide6.QtWidgets import QApplication, QMessageBox

    from remilia.pet_widget import RemiliaPet
    from remilia.settings import GIF_DIR

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    configure_mac_accessory()

    if not GIF_DIR.exists():
        QMessageBox.critical(None, "错误", f"找不到资源：\n{GIF_DIR}")
        return 1

    pet = RemiliaPet()
    pet.show()
    QTimer.singleShot(0, lambda: pet._reassert_pin(bring_forward=True))
    return app.exec()
