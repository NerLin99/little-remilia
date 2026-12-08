"""Soft hover bubble above the pet — companionship time."""
from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QTimer, Qt
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from remilia.macos import apply_mac_pin_all_spaces


class CompanionTip(QWidget):
    WINDOW_TITLE = "RemiliaTip"

    def __init__(self, always_on_top: bool = True, parent=None):
        super().__init__(parent)
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
        )
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowTitle(self.WINDOW_TITLE)
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setWindowOpacity(0.0)
        self._always_on_top = bool(always_on_top)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.bubble = QLabel(self)
        self.bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.bubble.setWordWrap(True)
        self.bubble.setMaximumWidth(520)
        self.bubble.setStyleSheet(
            "QLabel {"
            "  background: rgba(42, 34, 48, 235);"
            "  color: #f5e9ef;"
            "  border: 1px solid #8a3a55;"
            "  border-radius: 12px;"
            "  padding: 9px 16px;"
            "  font-size: 13px;"
            "  letter-spacing: 0.3px;"
            "}"
        )
        self.tail = QLabel("▾", self)
        self.tail.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.tail.setFixedHeight(12)
        self.tail.setStyleSheet(
            "QLabel {"
            "  color: #8a3a55;"
            "  background: transparent;"
            "  font-size: 14px;"
            "  padding: 0;"
            "}"
        )
        layout.addWidget(self.bubble)
        layout.addWidget(self.tail)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(220)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hiding = False
        self._below = False
        self._fade.finished.connect(self._on_fade_finished)

    def set_text(self, text: str) -> None:
        self.bubble.setText(text)
        self.bubble.adjustSize()
        self.adjustSize()

    def place_above(self, target: QWidget) -> None:
        geo = target.frameGeometry()
        screen = QApplication.screenAt(geo.center())
        if screen is None:
            screen = QApplication.primaryScreen()
        avail = screen.availableGeometry()

        x = geo.center().x() - self.width() // 2
        y_above = geo.top() - self.height() + 6
        below = y_above < avail.top() + 8
        if below != self._below:
            self._below = below
            layout = self.layout()
            layout.removeWidget(self.bubble)
            layout.removeWidget(self.tail)
            if below:
                self.tail.setText("▴")
                layout.addWidget(self.tail)
                layout.addWidget(self.bubble)
            else:
                self.tail.setText("▾")
                layout.addWidget(self.bubble)
                layout.addWidget(self.tail)
            self.adjustSize()

        y = geo.bottom() + 4 if self._below else (geo.top() - self.height() + 6)
        x = max(avail.left() + 8, min(x, avail.right() - self.width() - 8))
        self.move(x, y)

    def _reassert_pin(self) -> None:
        if self._always_on_top:
            # Join active fullscreen Space without recreating the Qt window.
            apply_mac_pin_all_spaces(
                self, True, bring_forward=True, touch_qt_flags=False
            )

    def fade_in(self) -> None:
        self._hiding = False
        self._fade.stop()
        self.show()
        QTimer.singleShot(0, self._reassert_pin)
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(1.0)
        self._fade.start()

    def fade_out(self) -> None:
        if not self.isVisible():
            return
        self._hiding = True
        self._fade.stop()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_finished(self) -> None:
        if self._hiding and self.windowOpacity() < 0.05:
            self.hide()
            self._hiding = False

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._reassert_pin)
