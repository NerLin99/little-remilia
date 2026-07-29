#!/usr/bin/env python3
"""Remilia desktop pet - macOS"""

from __future__ import annotations

import json
import os
import random
import sys
import time
from pathlib import Path

# iCloud paths (spaces / "~" in com~apple~CloudDocs) break Qt plugin discovery.
def _ensure_qt_plugin_path() -> None:
    try:
        import shutil
        import subprocess

        import PySide6

        src_root = Path(PySide6.__file__).resolve().parent / "Qt" / "plugins"
        if not (src_root / "platforms" / "libqcocoa.dylib").exists():
            return

        # Only relocate when the venv lives on a Qt-hostile path.
        if (" " not in str(src_root)) and ("~" not in str(src_root)):
            os.environ["QT_PLUGIN_PATH"] = str(src_root)
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(src_root / "platforms")
            return

        dest_root = Path.home() / ".cache" / "remilia" / "qt"
        # platforms is required; imageformats needed for GIF playback.
        needed = ("platforms", "imageformats", "styles", "iconengines")
        marker = dest_root / ".source"
        src_text = str(src_root)
        ready = (
            dest_root.is_dir()
            and not dest_root.is_symlink()
            and (dest_root / "platforms" / "libqcocoa.dylib").exists()
            and marker.exists()
            and marker.read_text(encoding="utf-8") == src_text
        )
        if not ready:
            if dest_root.is_symlink():
                dest_root.unlink()
            elif dest_root.exists():
                shutil.rmtree(dest_root)
            dest_root.mkdir(parents=True, exist_ok=True)
            for name in needed:
                src_dir = src_root / name
                if src_dir.is_dir():
                    # shutil.copytree from iCloud can produce unloadable dylibs; cp -R is reliable.
                    subprocess.run(
                        ["cp", "-R", str(src_dir), str(dest_root / name)],
                        check=True,
                    )
            marker.write_text(src_text, encoding="utf-8")

        os.environ["QT_PLUGIN_PATH"] = str(dest_root)
        os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(dest_root / "platforms")
    except Exception:
        pass


_ensure_qt_plugin_path()

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QAction, QIcon, QMovie, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

def resource_dir() -> Path:
    """Dev directory, or PyInstaller .app resource directory."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent


def settings_dir() -> Path:
    """Writable settings directory (.app bundle is usually read-only)."""
    if getattr(sys, "frozen", False):
        path = Path.home() / "Library" / "Application Support" / "Remilia"
        path.mkdir(parents=True, exist_ok=True)
        return path
    return Path(__file__).resolve().parent


APP_DIR = resource_dir()
GIF_DIR = APP_DIR / "assets" / "gif"
PIC_DIR = APP_DIR / "assets" / "pics"
OFFSET_PATH = APP_DIR / "offsets.json"
SETTINGS_PATH = settings_dir() / "settings.json"

IDLE = "idle.gif"
EXPRESSIONS = ["idle.gif", "smug.gif", "think.gif", "expect.gif"]
CLICK_REACTIONS = ["smug.gif", "think.gif", "expect.gif"]
DRAW_HOLD = "pen_idle.gif"
DRAW_EXPECT = "expect.gif"
DRAW_ANIMS = ["draw_continuous.gif", "draw_intermittent.gif"]

MIN_SCALE = 0.4
MAX_SCALE = 2.5
SCALE_STEP = 0.08
BASE_W, BASE_H = 257, 278


def load_json(path: Path, default):
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def apply_mac_pin_all_spaces(
    widget: QWidget,
    enabled: bool,
    *,
    bring_forward: bool = False,
    touch_qt_flags: bool = True,
) -> None:
    """Show on every Mission Control Space at the same position.

    Uses NSApp.windows() + title match (no Qt winId bridging — that segfaulted).
    Routine re-pin must not raise_/activate — that steals focus from other apps.
    """
    if bring_forward and touch_qt_flags:
        try:
            widget.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(enabled))
            widget.show()
            # Do not call raise_() — it makes the window key and steals focus.
        except Exception:
            pass

    if sys.platform != "darwin":
        return
    try:
        from AppKit import (
            NSApp,
            NSFloatingWindowLevel,
            NSNormalWindowLevel,
            NSWindowCollectionBehaviorCanJoinAllSpaces,
            NSWindowCollectionBehaviorFullScreenAuxiliary,
            NSWindowCollectionBehaviorManaged,
            NSWindowCollectionBehaviorMoveToActiveSpace,
        )

        title = widget.windowTitle() or "Remilia"
        for nswindow in list(NSApp.windows() or []):
            try:
                if str(nswindow.title() or "") != title:
                    continue
            except Exception:
                continue

            # Do not drag the user back to this window's Space when swiping.
            nswindow.setHidesOnDeactivate_(False)
            if enabled:
                nswindow.setCollectionBehavior_(
                    NSWindowCollectionBehaviorCanJoinAllSpaces
                    | NSWindowCollectionBehaviorFullScreenAuxiliary
                )
                nswindow.setLevel_(NSFloatingWindowLevel)
            else:
                nswindow.setCollectionBehavior_(
                    NSWindowCollectionBehaviorManaged
                    | NSWindowCollectionBehaviorMoveToActiveSpace
                )
                nswindow.setLevel_(NSNormalWindowLevel)
            # Only re-order when explicitly requested; never makeKeyAndOrderFront.
            if bring_forward:
                try:
                    nswindow.orderFrontRegardless()
                except Exception:
                    pass
    except Exception:
        pass


def configure_mac_accessory() -> None:
    """Run as accessory app (no Dock bounce / focus steal)."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApp, NSApplicationActivationPolicyAccessory

        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    except Exception:
        pass


class ArtworkPopup(QWidget):
    """Top-right popup for a random artwork."""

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


class CompanionTip(QWidget):
    """Soft hover bubble above the pet — companionship time."""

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


class RemiliaPet(QWidget):
    def __init__(self):
        super().__init__()
        settings = load_json(SETTINGS_PATH, {})
        self.offsets = load_json(OFFSET_PATH, {})

        self.scale = float(settings.get("scale", 1.0) or 1.0)
        self.scale = max(MIN_SCALE, min(MAX_SCALE, self.scale))
        self.always_on_top = bool(settings.get("always_on_top", True))
        self.current_gif = IDLE
        self.anchor = QPoint(0, 0)
        self.dragging = False
        self.drag_offset = QPoint()
        self.busy = False
        self._click_armed = False
        self._expr_index = 0
        self._artwork: ArtworkPopup | None = None
        self._companion_tip: CompanionTip | None = None
        self._hovering = False
        self._session_started = time.monotonic()
        self._movies: dict[str, QMovie] = {}
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(220)
        self._click_timer.timeout.connect(self._on_click)

        self.setWindowTitle("Remilia")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self._apply_window_flags(re_show=False)

        icon_path = APP_DIR / "assets" / "favicon.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        self.label = QLabel(self)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.label.setStyleSheet("background: transparent;")

        self._preload_movies()
        self._place_initial(settings)
        self.set_gif(IDLE, force=True)

        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(12000)
        self._idle_timer.timeout.connect(self._maybe_idle_fidget)
        self._idle_timer.start()

        self._tip_refresh = QTimer(self)
        self._tip_refresh.setInterval(15000)
        self._tip_refresh.timeout.connect(self._refresh_companion_tip)

        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_app_state_changed)

    def _apply_window_flags(self, re_show: bool = True) -> None:
        # Avoid Qt.Tool / NSPanel — it hides when another app is focused.
        # WindowDoesNotAcceptFocus: click/drag the pet without taking keyboard focus.
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Window
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if self.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if re_show:
            self.show()
            QTimer.singleShot(0, lambda: self._reassert_pin(bring_forward=True))

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, lambda: self._reassert_pin(bring_forward=True))

    def _reassert_pin(self, bring_forward: bool = False) -> None:
        # Quiet re-pin must not call show() — that can re-activate and steal focus.
        if bring_forward and not self.isVisible():
            self.show()
        apply_mac_pin_all_spaces(
            self, self.always_on_top, bring_forward=bring_forward
        )

    def _on_app_state_changed(self, state) -> None:
        # Quietly re-apply Space/level after switches — never raise/activate.
        if state in (
            Qt.ApplicationState.ApplicationInactive,
            Qt.ApplicationState.ApplicationActive,
        ):
            QTimer.singleShot(0, lambda: self._reassert_pin(bring_forward=False))

    def set_always_on_top(self, enabled: bool) -> None:
        if self.always_on_top == enabled:
            return
        self.always_on_top = bool(enabled)
        self._apply_window_flags(re_show=True)
        if self._companion_tip is not None:
            self._companion_tip.close()
            self._companion_tip = None
            if self._hovering:
                self._show_companion_tip()
        self.save_settings()

    def _preload_movies(self) -> None:
        for path in sorted(GIF_DIR.glob("*.gif")):
            movie = QMovie(str(path))
            movie.setCacheMode(QMovie.CacheMode.CacheAll)
            self._movies[path.name] = movie

    def _place_initial(self, settings: dict) -> None:
        screen = QApplication.primaryScreen().availableGeometry()
        w = int(BASE_W * self.scale)
        h = int(BASE_H * self.scale)
        x = settings.get("x")
        y = settings.get("y")
        if x is None or y is None:
            x = screen.right() - w - 40
            y = screen.bottom() - h - 40
        self.anchor = QPoint(int(x), int(y))
        self.anchor = self._clamp_anchor(self.anchor, w, h)
        self.move(self.anchor)

    def _clamp_anchor(self, anchor: QPoint, w: int, h: int) -> QPoint:
        """Keep the pet on a visible screen (saved coords can be off-screen)."""
        app = QApplication.instance()
        screens = app.screens() if app is not None else []
        rects = [s.availableGeometry() for s in screens] or [
            QApplication.primaryScreen().availableGeometry()
        ]
        # If any corner/center of the pet is inside a screen, keep it.
        probe = anchor + QPoint(w // 2, h // 2)
        for r in rects:
            if r.contains(probe):
                return anchor
        # Fall back to primary bottom-right.
        screen = QApplication.primaryScreen().availableGeometry()
        return QPoint(screen.right() - w - 40, screen.bottom() - h - 40)

    def offset_for(self, name: str) -> QPoint:
        data = self.offsets.get(name, {"x": 0, "y": 0})
        return QPoint(int(data.get("x", 0) * self.scale), int(data.get("y", 0) * self.scale))

    def set_gif(self, name: str, force: bool = False) -> None:
        if not force and (self.busy and name not in DRAW_ANIMS + [DRAW_HOLD, DRAW_EXPECT]):
            return
        movie = self._movies.get(name)
        if movie is None:
            return

        old = self.label.movie()
        if old is not None and old is not movie:
            old.stop()

        self.current_gif = name
        frame = movie.currentPixmap()
        if frame.isNull():
            movie.jumpToFrame(0)
            frame = movie.currentPixmap()
        fw = max(1, frame.width())
        fh = max(1, frame.height())
        target = QSize(int(fw * self.scale), int(fh * self.scale))
        movie.setScaledSize(target)

        self.label.setMovie(movie)
        self.label.resize(target)
        self.resize(target)
        off = self.offset_for(name)
        self.move(self.anchor + off)
        movie.start()

    def sync_anchor_from_pos(self) -> None:
        off = self.offset_for(self.current_gif)
        self.anchor = self.pos() - off

    def save_settings(self) -> None:
        self.sync_anchor_from_pos()
        save_json(
            SETTINGS_PATH,
            {
                "x": self.anchor.x(),
                "y": self.anchor.y(),
                "scale": round(self.scale, 3),
                "always_on_top": self.always_on_top,
            },
        )

    def reset_pose(self) -> None:
        screen = QApplication.primaryScreen().availableGeometry()
        self.scale = 1.0
        w = int(BASE_W * self.scale)
        h = int(BASE_H * self.scale)
        self.anchor = QPoint(screen.right() - w - 40, screen.bottom() - h - 40)
        self.busy = False
        self.set_gif(IDLE, force=True)
        self.save_settings()

    def _maybe_idle_fidget(self) -> None:
        if self.busy or self.dragging or self.current_gif != IDLE:
            return
        if random.random() < 0.35:
            reaction = random.choice(CLICK_REACTIONS)
            self.set_gif(reaction, force=True)
            QTimer.singleShot(2800, lambda: self._return_idle_if_idle(reaction))

    def _return_idle_if_idle(self, expected: str) -> None:
        if not self.busy and self.current_gif == expected:
            self.set_gif(IDLE, force=True)

    def companion_minutes(self) -> int:
        return max(0, int((time.monotonic() - self._session_started) // 60))

    def companion_message(self) -> str:
        minutes = self.companion_minutes()
        if minutes < 1:
            return "小蕾米刚刚开始陪你啦～"
        return f"小蕾米已经陪你 {minutes} 分钟啦"

    def _ensure_companion_tip(self) -> CompanionTip:
        if self._companion_tip is None:
            self._companion_tip = CompanionTip(always_on_top=self.always_on_top)
        return self._companion_tip

    def _show_companion_tip(self) -> None:
        if self.dragging:
            return
        tip = self._ensure_companion_tip()
        tip.set_text(self.companion_message())
        tip.place_above(self)
        tip.fade_in()
        if not self._tip_refresh.isActive():
            self._tip_refresh.start()

    def _hide_companion_tip(self) -> None:
        self._tip_refresh.stop()
        if self._companion_tip is not None:
            self._companion_tip.fade_out()

    def _refresh_companion_tip(self) -> None:
        if not self._hovering or self.dragging or self._companion_tip is None:
            return
        if not self._companion_tip.isVisible():
            return
        tip = self._companion_tip
        tip.set_text(self.companion_message())
        tip.place_above(self)

    def enterEvent(self, event):
        self._hovering = True
        self._show_companion_tip()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovering = False
        self._hide_companion_tip()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.dragging = True
            self._click_armed = True
            self._hide_companion_tip()
            self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._hide_companion_tip()
            self._show_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event):
        if self.dragging and event.buttons() & Qt.MouseButton.LeftButton:
            self._click_armed = False
            new_pos = event.globalPosition().toPoint() - self.drag_offset
            self.move(new_pos)
            self.sync_anchor_from_pos()
            event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            was_click = self._click_armed and not self.busy
            self.dragging = False
            self._click_armed = False
            self.sync_anchor_from_pos()
            self.save_settings()
            if was_click:
                self._click_timer.start()
            if self._hovering:
                self._show_companion_tip()
            # Don't keep app activation after drag/click — other apps stay usable.
            QTimer.singleShot(0, self._resign_key_quietly)
            event.accept()

    def _resign_key_quietly(self) -> None:
        if sys.platform != "darwin":
            return
        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return
        try:
            from AppKit import NSApp

            key = NSApp.keyWindow()
            if key is not None:
                key.resignKeyWindow()
            main = NSApp.mainWindow()
            if main is not None:
                main.resignMainWindow()
        except Exception:
            pass

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.busy:
            self._click_armed = False
            self._click_timer.stop()
            self._expr_index = (self._expr_index + 1) % len(EXPRESSIONS)
            self.set_gif(EXPRESSIONS[self._expr_index], force=True)
            event.accept()

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta == 0:
            return
        old_scale = self.scale
        if delta > 0:
            self.scale = min(MAX_SCALE, self.scale + SCALE_STEP)
        else:
            self.scale = max(MIN_SCALE, self.scale - SCALE_STEP)
        if abs(self.scale - old_scale) < 1e-6:
            return
        # Keep anchor stable while scaling
        self.sync_anchor_from_pos()
        self.set_gif(self.current_gif, force=True)
        self.save_settings()
        event.accept()

    def _on_click(self) -> None:
        reaction = random.choice(CLICK_REACTIONS)
        self.set_gif(reaction, force=True)
        QTimer.singleShot(2200, lambda: self._return_idle_if_idle(reaction))

    def _show_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #2a2230; color: #f5e9ef; border: 1px solid #8a3a55; }"
            "QMenu::item:selected { background: #6b2a40; }"
            "QMenu::indicator:checked { background: #c45a78; border-radius: 2px; }"
        )
        act_draw = QAction("Draw", self)
        act_reset = QAction("Reset position & size", self)
        act_top = QAction("Always on top", self)
        act_top.setCheckable(True)
        act_top.setChecked(self.always_on_top)
        act_top.setToolTip("Stay above other windows on every desktop Space")
        act_about = QAction("About", self)
        act_quit = QAction("Quit", self)
        act_draw.triggered.connect(self.start_drawing)
        act_reset.triggered.connect(self.reset_pose)
        act_top.triggered.connect(self.set_always_on_top)
        act_about.triggered.connect(self.show_about)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_draw)
        menu.addAction(act_reset)
        menu.addSeparator()
        menu.addAction(act_top)
        menu.addSeparator()
        menu.addAction(act_about)
        menu.addAction(act_quit)
        menu.exec(global_pos)

    def show_about(self) -> None:
        QMessageBox.information(
            self,
            "About",
            "Original author: bilibili ZanyZebra\n"
            "This work is free. If you paid for it, request a refund.\n\n"
            "macOS port: recreated from original assets and controls.",
        )

    def start_drawing(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.set_gif(DRAW_HOLD, force=True)
        QTimer.singleShot(900, self._drawing_expect)

    def _drawing_expect(self) -> None:
        if not self.busy:
            return
        self.set_gif(DRAW_EXPECT, force=True)
        QTimer.singleShot(1100, self._drawing_paint)

    def _estimate_movie_ms(self, movie: QMovie) -> int:
        frames = movie.frameCount()
        if frames <= 0:
            return 3500
        delay = movie.nextFrameDelay()
        if delay <= 0:
            delay = 80
        return max(2500, min(frames * delay, 8000))

    def _drawing_paint(self) -> None:
        if not self.busy:
            return
        anim = random.choice(DRAW_ANIMS)
        movie = self._movies[anim]
        duration = self._estimate_movie_ms(movie)
        self.set_gif(anim, force=True)
        QTimer.singleShot(duration, self._drawing_finish)

    def _drawing_finish(self) -> None:
        pics = sorted(PIC_DIR.glob("*.png")) + sorted(PIC_DIR.glob("*.jpg"))
        if pics:
            path = random.choice(pics)
            pm = QPixmap(str(path))
            if not pm.isNull():
                if self._artwork is not None:
                    self._artwork.close()
                self._artwork = ArtworkPopup(pm, always_on_top=self.always_on_top)
                self._artwork.show()
        self.busy = False
        self.set_gif(IDLE, force=True)

    def quit_app(self) -> None:
        self._hide_companion_tip()
        if self._companion_tip is not None:
            self._companion_tip.close()
            self._companion_tip = None
        self.save_settings()
        QApplication.instance().quit()

    def closeEvent(self, event):
        if self._companion_tip is not None:
            self._companion_tip.close()
            self._companion_tip = None
        self.save_settings()
        super().closeEvent(event)


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(True)
    configure_mac_accessory()

    if not GIF_DIR.exists():
        QMessageBox.critical(None, "Error", f"Assets not found:\n{GIF_DIR}")
        return 1

    pet = RemiliaPet()
    pet.show()
    QTimer.singleShot(0, lambda: pet._reassert_pin(bring_forward=True))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
