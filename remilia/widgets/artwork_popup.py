"""Top-right popup for a random artwork."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from remilia.macos import apply_mac_pin_all_spaces


class ArtworkPopup(QWidget):
    def __init__(self, pixmap: QPixmap, always_on_top: bool = True, parent=None):
        super().__init__(parent)
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self.label = QLabel(self)
        max_side = 320
        scaled = pixmap.scaled(
            max_side,
            max_side,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.label.setPixmap(scaled)
        self.label.setStyleSheet(
            "background: rgba(20, 16, 28, 220);"
            "border: 2px solid rgba(180, 60, 90, 200);"
            "border-radius: 8px;"
            "padding: 6px;"
        )
        self.label.adjustSize()
        self.resize(self.label.size())

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 24, screen.top() + 24)

        QTimer.singleShot(4500, self.close)

    def showEvent(self, event):
        super().showEvent(event)
        if self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint:
            apply_mac_pin_all_spaces(self, True, bring_forward=True)

    def mousePressEvent(self, event):
        self.close()
