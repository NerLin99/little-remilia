"""RemiliaPet widget: the desktop pet window and its interactions."""
from __future__ import annotations

import random
import time
from datetime import date

from PySide6.QtCore import QPoint, QSize, QTimer, Qt
from PySide6.QtGui import QAction, QIcon, QMovie, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QMessageBox, QWidget

from remilia import behavior
from remilia.content.dialogue import (
    REST_LINES,
    SITTING_LINES,
    WELCOME_LINES,
    format_minutes,
    greeting_lines_for_period,
    period_of_day,
)
from remilia.macos import (
    apply_mac_pin_all_spaces,
    install_lock_observer,
    remove_lock_observer,
    resign_key_quietly,
)
from remilia.settings import (
    APP_DIR,
    GIF_DIR,
    OFFSET_PATH,
    PIC_DIR,
    SETTINGS_PATH,
    load_json,
    save_json,
)
from remilia.widgets.artwork_popup import ArtworkPopup
from remilia.widgets.companion_tip import CompanionTip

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

# Feature defaults / timing
DEFAULT_REST_INTERVAL_MIN = 45
SITTING_IDLE_MIN = 30
AUTO_DRAW_MIN_MS = 10 * 60 * 1000
AUTO_DRAW_MAX_MS = 18 * 60 * 1000
TIME_FLUSH_MS = 60 * 1000

MENU_STYLE = (
    "QMenu { background: #2a2230; color: #f5e9ef; border: 1px solid #8a3a55; }"
    "QMenu::item:selected { background: #6b2a40; }"
    "QMenu::indicator:checked { background: #c45a78; border-radius: 2px; }"
)


class RemiliaPet(QWidget):
    def __init__(self):
        super().__init__()
        settings = load_json(SETTINGS_PATH, {})
        self.offsets = load_json(OFFSET_PATH, {})

        self.scale = float(settings.get("scale", 1.0) or 1.0)
        self.scale = max(MIN_SCALE, min(MAX_SCALE, self.scale))
        self.always_on_top = bool(settings.get("always_on_top", True))
        self.auto_draw = bool(settings.get("auto_draw", False))
        self.welcome_back = bool(settings.get("welcome_back", True))
        self.rest_reminder = bool(settings.get("rest_reminder", True))
        self.rest_interval_min = int(
            settings.get("rest_interval_min", DEFAULT_REST_INTERVAL_MIN) or DEFAULT_REST_INTERVAL_MIN
        )
        self.rest_interval_min = max(15, min(180, self.rest_interval_min))

        self.total_seconds = float(settings.get("total_seconds", 0) or 0)
        self.today_seconds = float(settings.get("today_seconds", 0) or 0)
        self.today_date = str(settings.get("today_date") or date.today().isoformat())
        self._check_day_rollover()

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
        self._last_interact = time.monotonic()
        self._announce_token = 0
        self._screen_locked = False
        self._lock_obs = None
        self._sitting_nudged = False
        self._last_welcome_at = 0.0
        self._greeted_period = period_of_day()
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

        self._time_flush = QTimer(self)
        self._time_flush.setInterval(TIME_FLUSH_MS)
        self._time_flush.timeout.connect(self._on_time_flush)
        self._time_flush.start()

        self._auto_draw_timer = QTimer(self)
        self._auto_draw_timer.setSingleShot(True)
        self._auto_draw_timer.timeout.connect(self._on_auto_draw)

        self._rest_timer = QTimer(self)
        self._rest_timer.timeout.connect(self._on_rest_reminder)

        self._sitting_timer = QTimer(self)
        self._sitting_timer.setInterval(60 * 1000)
        self._sitting_timer.timeout.connect(self._maybe_sitting_nudge)
        self._sitting_timer.start()

        self._period_timer = QTimer(self)
        self._period_timer.setInterval(60 * 1000)
        self._period_timer.timeout.connect(self._maybe_period_greeting)
        self._period_timer.start()

        app = QApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_app_state_changed)

        self._install_lock_observer()
        self._sync_feature_timers()
        QTimer.singleShot(900, self._startup_greeting)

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

    def set_auto_draw(self, enabled: bool) -> None:
        self.auto_draw = bool(enabled)
        self._sync_feature_timers()
        self.save_settings()

    def set_welcome_back(self, enabled: bool) -> None:
        self.welcome_back = bool(enabled)
        self.save_settings()

    def set_rest_reminder(self, enabled: bool) -> None:
        self.rest_reminder = bool(enabled)
        self._sync_feature_timers()
        self.save_settings()

    def _note_interaction(self) -> None:
        self._last_interact = time.monotonic()

    def _check_day_rollover(self) -> None:
        self.today_date, self.today_seconds = behavior.check_day_rollover(
            self.today_date, self.today_seconds
        )

    def _flush_companion_time(self) -> None:
        now = time.monotonic()
        elapsed = max(0.0, now - self._session_started)
        self._session_started = now
        if elapsed <= 0 or self._screen_locked:
            return
        self._check_day_rollover()
        self.today_seconds += elapsed
        self.total_seconds += elapsed

    def _on_time_flush(self) -> None:
        self._flush_companion_time()
        self.save_settings(flush_time=False)

    def live_today_seconds(self) -> float:
        self._check_day_rollover()
        if self._screen_locked:
            return self.today_seconds
        return self.today_seconds + max(0.0, time.monotonic() - self._session_started)

    def live_total_seconds(self) -> float:
        if self._screen_locked:
            return self.total_seconds
        return self.total_seconds + max(0.0, time.monotonic() - self._session_started)

    def companion_message(self) -> str:
        return behavior.companion_message(
            self.live_today_seconds(), self.live_total_seconds()
        )

    def _announce(
        self,
        text: str,
        *,
        hold_ms: int = 3400,
        expression: str | None = None,
    ) -> None:
        if expression and not self.busy and not self.dragging:
            self.set_gif(expression, force=True)
            QTimer.singleShot(hold_ms, lambda: self._return_idle_if_idle(expression))
        tip = self._ensure_companion_tip()
        tip.set_text(text)
        tip.place_above(self)
        tip.fade_in()
        self._announce_token += 1
        token = self._announce_token

        def _hide() -> None:
            if token != self._announce_token:
                return
            if not self._hovering:
                self._hide_companion_tip()

        QTimer.singleShot(hold_ms, _hide)

    def _startup_greeting(self) -> None:
        period = period_of_day()
        self._greeted_period = period
        line = random.choice(greeting_lines_for_period(period))
        self._announce(line, expression=random.choice(CLICK_REACTIONS))

    def _maybe_period_greeting(self) -> None:
        if self.busy or self.dragging or self._screen_locked:
            return
        period = period_of_day()
        if period == self._greeted_period:
            return
        self._greeted_period = period
        line = random.choice(greeting_lines_for_period(period))
        self._announce(line, expression=random.choice(CLICK_REACTIONS))

    def _maybe_sitting_nudge(self) -> None:
        if self.busy or self.dragging or self._screen_locked or self._hovering:
            return
        idle_min = (time.monotonic() - self._last_interact) / 60.0
        if idle_min < SITTING_IDLE_MIN:
            return
        # Only nudge once per sitting stretch.
        if getattr(self, "_sitting_nudged", False):
            return
        self._sitting_nudged = True
        self._announce(
            random.choice(SITTING_LINES),
            expression=random.choice(CLICK_REACTIONS),
        )

    def _sync_feature_timers(self) -> None:
        if self.auto_draw:
            if not self._auto_draw_timer.isActive():
                self._schedule_auto_draw()
        else:
            self._auto_draw_timer.stop()

        if self.rest_reminder:
            interval_ms = self.rest_interval_min * 60 * 1000
            if self._rest_timer.interval() != interval_ms or not self._rest_timer.isActive():
                self._rest_timer.setInterval(interval_ms)
                self._rest_timer.start()
        else:
            self._rest_timer.stop()

    def _schedule_auto_draw(self) -> None:
        if not self.auto_draw:
            self._auto_draw_timer.stop()
            return
        delay = random.randint(AUTO_DRAW_MIN_MS, AUTO_DRAW_MAX_MS)
        self._auto_draw_timer.start(delay)

    def _on_auto_draw(self) -> None:
        if self.auto_draw and not self.busy and not self.dragging and not self._screen_locked:
            self.start_drawing()
        self._schedule_auto_draw()

    def _on_rest_reminder(self) -> None:
        if not self.rest_reminder or self.busy or self.dragging or self._screen_locked:
            return
        self._announce(
            random.choice(REST_LINES),
            expression=random.choice(CLICK_REACTIONS),
        )

    def _install_lock_observer(self) -> None:
        self._lock_obs = install_lock_observer(self)

    def _on_screen_locked(self) -> None:
        self._flush_companion_time()
        self._screen_locked = True
        self._session_started = time.monotonic()

    def _on_screen_unlocked(self) -> None:
        was_locked = self._screen_locked
        self._screen_locked = False
        self._session_started = time.monotonic()
        if was_locked and self.welcome_back:
            QTimer.singleShot(600, self._do_welcome_back)

    def _on_system_wake(self) -> None:
        if self.welcome_back and not self._screen_locked:
            QTimer.singleShot(800, self._do_welcome_back)

    def _do_welcome_back(self) -> None:
        if not self.welcome_back or self.busy or self.dragging:
            return
        now = time.monotonic()
        if now - self._last_welcome_at < 8.0:
            return
        self._last_welcome_at = now
        self._announce(
            random.choice(WELCOME_LINES),
            expression=random.choice(CLICK_REACTIONS),
        )
        self._note_interaction()
        self._sitting_nudged = False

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

    def save_settings(self, *, flush_time: bool = True) -> None:
        self.sync_anchor_from_pos()
        if flush_time:
            self._flush_companion_time()
        save_json(
            SETTINGS_PATH,
            {
                "x": self.anchor.x(),
                "y": self.anchor.y(),
                "scale": round(self.scale, 3),
                "always_on_top": self.always_on_top,
                "auto_draw": self.auto_draw,
                "welcome_back": self.welcome_back,
                "rest_reminder": self.rest_reminder,
                "rest_interval_min": self.rest_interval_min,
                "total_seconds": round(self.total_seconds, 1),
                "today_seconds": round(self.today_seconds, 1),
                "today_date": self.today_date,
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
        self._note_interaction()
        self._sitting_nudged = False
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
            self._note_interaction()
            self._sitting_nudged = False
            self._hide_companion_tip()
            self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._note_interaction()
            self._sitting_nudged = False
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
        resign_key_quietly()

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
        menu.setStyleSheet(MENU_STYLE)

        act_draw = QAction("画画", self)
        act_reset = QAction("重置位置和大小", self)

        act_top = QAction("始终置顶", self)
        act_top.setCheckable(True)
        act_top.setChecked(self.always_on_top)
        act_top.setToolTip("在每个桌面 Space 保持在最前")

        act_auto = QAction("自动画画", self)
        act_auto.setCheckable(True)
        act_auto.setChecked(self.auto_draw)
        act_auto.setToolTip("隔一段时间自己掏笔画画")

        act_welcome = QAction("离开回来打招呼", self)
        act_welcome.setCheckable(True)
        act_welcome.setChecked(self.welcome_back)
        act_welcome.setToolTip("锁屏或唤醒后说「欢迎回来」")

        act_rest = QAction(f"休息提醒（每 {self.rest_interval_min} 分钟）", self)
        act_rest.setCheckable(True)
        act_rest.setChecked(self.rest_reminder)
        act_rest.setToolTip("久坐后轻声提醒你休息")

        act_about = QAction("关于", self)
        act_quit = QAction("退出", self)

        act_draw.triggered.connect(self.start_drawing)
        act_reset.triggered.connect(self.reset_pose)
        act_top.triggered.connect(self.set_always_on_top)
        act_auto.triggered.connect(self.set_auto_draw)
        act_welcome.triggered.connect(self.set_welcome_back)
        act_rest.triggered.connect(self.set_rest_reminder)
        act_about.triggered.connect(self.show_about)
        act_quit.triggered.connect(self.quit_app)

        menu.addAction(act_draw)
        menu.addAction(act_reset)
        menu.addSeparator()
        menu.addAction(act_top)
        menu.addAction(act_auto)
        menu.addAction(act_welcome)
        menu.addAction(act_rest)
        menu.addSeparator()
        menu.addAction(act_about)
        menu.addAction(act_quit)
        menu.exec(global_pos)

    def show_about(self) -> None:
        today_m = format_minutes(self.live_today_seconds())
        total_m = format_minutes(self.live_total_seconds())
        QMessageBox.information(
            self,
            "关于",
            "原作者：bilibili ZanyZebra\n"
            "本作品免费。若你付费购买，请申请退款。\n\n"
            "macOS 移植版：基于原版资源与操作重制。\n\n"
            f"今天陪伴：{today_m} 分钟\n"
            f"累计陪伴：{total_m} 分钟",
        )

    def start_drawing(self) -> None:
        if self.busy:
            return
        self.busy = True
        self._note_interaction()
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
        if self.auto_draw:
            self._schedule_auto_draw()

    def quit_app(self) -> None:
        self._hide_companion_tip()
        if self._companion_tip is not None:
            self._companion_tip.close()
            self._companion_tip = None
        remove_lock_observer(self._lock_obs)
        self._lock_obs = None
        self.save_settings()
        QApplication.instance().quit()

    def closeEvent(self, event):
        if self._companion_tip is not None:
            self._companion_tip.close()
            self._companion_tip = None
        remove_lock_observer(self._lock_obs)
        self._lock_obs = None
        self.save_settings()
        super().closeEvent(event)
