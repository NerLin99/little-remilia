"""RemiliaPet widget: the desktop pet window and its interactions."""
from __future__ import annotations

import random
import time
import logging
from datetime import date

from PySide6.QtCore import QPoint, QSize, QTimer, Qt
from PySide6.QtGui import QIcon, QMovie, QPixmap, QRegion, QTransform
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QWidget

from remilia import behavior
from remilia.content.dialogue import (
    REST_LINES,
    SITTING_LINES,
    WELCOME_LINES,
    format_minutes,
    greeting_lines_for_period,
    period_of_day,
)
from remilia.diagnostics import diagnostic_text
from remilia.macos import (
    apply_mac_pin_all_spaces,
    install_lock_observer,
    remove_lock_observer,
    resign_key_quietly,
)
from remilia.preferences import (
    DEFAULT_REST_INTERVAL_MIN,
    auto_draw_range,
    bounded_bool,
    bounded_float,
    bounded_int,
    mapping_value,
)
from remilia.resources import (
    CLICK_REACTIONS,
    DRAW_ANIMS,
    DRAW_EXPECT,
    DRAW_HOLD,
    EXPRESSIONS,
    IDLE,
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
from remilia.state import PetState
from remilia.widgets.artwork_popup import ArtworkPopup
from remilia.widgets.companion_tip import CompanionTip
from remilia.widgets.pet_menu import PetMenu

log = logging.getLogger(__name__)

MIN_SCALE = 0.4
MAX_SCALE = 2.5
SCALE_STEP = 0.08
BASE_W, BASE_H = 257, 278

# Feature defaults / timing
SITTING_IDLE_MIN = 30
TIME_FLUSH_MS = 60 * 1000

class RemiliaPet(QWidget):
    def __init__(self):
        super().__init__()
        settings = mapping_value(load_json(SETTINGS_PATH, {}))
        self.offsets = mapping_value(load_json(OFFSET_PATH, {}))

        self.scale = bounded_float(settings.get("scale"), 1.0, MIN_SCALE, MAX_SCALE)
        self.always_on_top = bounded_bool(settings.get("always_on_top"), True)
        self.auto_draw = bounded_bool(settings.get("auto_draw"), False)
        self.welcome_back = bounded_bool(settings.get("welcome_back"), True)
        self.rest_reminder = bounded_bool(settings.get("rest_reminder"), True)
        self.quiet_mode = bounded_bool(settings.get("quiet_mode"), False)
        self.launch_greeting = bounded_bool(settings.get("launch_greeting"), True)
        self.precise_hit_area = bounded_bool(settings.get("precise_hit_area"), True)
        self.rest_interval_min = bounded_int(
            settings.get("rest_interval_min"), DEFAULT_REST_INTERVAL_MIN, 15, 180
        )
        self.auto_draw_min_min, self.auto_draw_max_min = auto_draw_range(settings)

        self.total_seconds = bounded_float(
            settings.get("total_seconds"), 0.0, 0.0, 1_000_000_000_000.0
        )
        self.today_seconds = bounded_float(
            settings.get("today_seconds"), 0.0, 0.0, 86_400.0
        )
        self.today_date = str(settings.get("today_date") or date.today().isoformat())
        self._check_day_rollover()

        self.current_gif = IDLE
        self.anchor = QPoint(0, 0)
        self.dragging = False
        self.drag_offset = QPoint()
        self.state = PetState.IDLE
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
        self._native_sizes: dict[str, QSize] = {}
        self._native_regions: dict[str, QRegion] = {}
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
            app.screenAdded.connect(self._on_screen_added)
            app.screenRemoved.connect(self._on_screen_layout_changed)
            for screen in app.screens():
                screen.availableGeometryChanged.connect(self._on_screen_layout_changed)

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

    @property
    def busy(self) -> bool:
        return self.state.is_busy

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

    def set_quiet_mode(self, enabled: bool) -> None:
        self.quiet_mode = bool(enabled)
        self._sync_feature_timers()
        self.save_settings()

    def set_launch_greeting(self, enabled: bool) -> None:
        self.launch_greeting = bool(enabled)
        self.save_settings()

    def set_precise_hit_area(self, enabled: bool) -> None:
        self.precise_hit_area = bool(enabled)
        self._apply_input_mask()
        self.save_settings()

    def set_scale(self, scale: float) -> None:
        new_scale = round(bounded_float(scale, 1.0, MIN_SCALE, MAX_SCALE), 3)
        if abs(new_scale - self.scale) < 1e-6:
            return
        # Keep the character's feet (bottom-center) anchored while resizing.
        feet = QPoint(
            self.pos().x() + self.width() // 2,
            self.pos().y() + self.height(),
        )
        self.scale = new_scale
        self.set_gif(self.current_gif, force=True)
        self.move(QPoint(feet.x() - self.width() // 2, feet.y() - self.height()))
        self.sync_anchor_from_pos()
        self.save_settings()

    def set_rest_interval(self, minutes: int) -> None:
        self.rest_interval_min = bounded_int(minutes, DEFAULT_REST_INTERVAL_MIN, 15, 180)
        self._sync_feature_timers()
        self.save_settings()

    def set_auto_draw_range(self, minimum: int, maximum: int) -> None:
        values = {"auto_draw_min_min": minimum, "auto_draw_max_min": maximum}
        self.auto_draw_min_min, self.auto_draw_max_min = auto_draw_range(values)
        self._auto_draw_timer.stop()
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
        if self.quiet_mode or not self.launch_greeting:
            return
        line = random.choice(greeting_lines_for_period(period))
        self._announce(line, expression=random.choice(CLICK_REACTIONS))

    def _maybe_period_greeting(self) -> None:
        if self.quiet_mode or self.busy or self.dragging or self._screen_locked:
            return
        period = period_of_day()
        if period == self._greeted_period:
            return
        self._greeted_period = period
        line = random.choice(greeting_lines_for_period(period))
        self._announce(line, expression=random.choice(CLICK_REACTIONS))

    def _maybe_sitting_nudge(self) -> None:
        if (
            self.quiet_mode
            or self.busy
            or self.dragging
            or self._screen_locked
            or self._hovering
        ):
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
        if self.auto_draw and not self.quiet_mode:
            if not self._auto_draw_timer.isActive():
                self._schedule_auto_draw()
        else:
            self._auto_draw_timer.stop()

        if self.rest_reminder and not self.quiet_mode:
            interval_ms = self.rest_interval_min * 60 * 1000
            if self._rest_timer.interval() != interval_ms or not self._rest_timer.isActive():
                self._rest_timer.setInterval(interval_ms)
                self._rest_timer.start()
        else:
            self._rest_timer.stop()

    def _schedule_auto_draw(self) -> None:
        if not self.auto_draw or self.quiet_mode:
            self._auto_draw_timer.stop()
            return
        delay = random.randint(
            self.auto_draw_min_min * 60 * 1000,
            self.auto_draw_max_min * 60 * 1000,
        )
        self._auto_draw_timer.start(delay)

    def _on_auto_draw(self) -> None:
        if (
            self.auto_draw
            and not self.quiet_mode
            and not self.busy
            and not self.dragging
            and not self._screen_locked
        ):
            self.start_drawing()
        self._schedule_auto_draw()

    def _on_rest_reminder(self) -> None:
        if (
            not self.rest_reminder
            or self.quiet_mode
            or self.busy
            or self.dragging
            or self._screen_locked
        ):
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
        if was_locked and self.welcome_back and not self.quiet_mode:
            QTimer.singleShot(600, self._do_welcome_back)

    def _on_system_wake(self) -> None:
        if self.welcome_back and not self.quiet_mode and not self._screen_locked:
            QTimer.singleShot(800, self._do_welcome_back)

    def _do_welcome_back(self) -> None:
        if not self.welcome_back or self.quiet_mode or self.busy or self.dragging:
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
            if not movie.isValid():
                log.error("Skipping invalid animation: %s", path)
                continue
            movie.setCacheMode(QMovie.CacheMode.CacheAll)
            # Record the native (unscaled) frame size once; scaling always
            # derives from this so repeated resizes can never accumulate.
            frame = movie.currentPixmap()
            if frame.isNull():
                movie.jumpToFrame(0)
                frame = movie.currentPixmap()
            if not frame.isNull():
                self._native_sizes[path.name] = frame.size()
            self._movies[path.name] = movie

    def _scaled_size(self, name: str) -> QSize:
        """Target size for an animation, computed from its native size."""
        base = self._native_sizes.get(name)
        if base is None or base.isEmpty():
            return QSize(int(BASE_W * self.scale), int(BASE_H * self.scale))
        return QSize(round(base.width() * self.scale), round(base.height() * self.scale))

    def _native_region(self, name: str) -> QRegion | None:
        """Union of every frame's opaque outline for one GIF, built once."""
        region = self._native_regions.get(name)
        if region is not None:
            return region
        path = GIF_DIR / name
        if not path.is_file():
            return None
        probe = QMovie(str(path))
        if not probe.isValid():
            return None
        probe.setCacheMode(QMovie.CacheMode.CacheAll)
        union = QRegion()
        for frame in range(probe.frameCount()):
            if probe.jumpToFrame(frame):
                pixmap = probe.currentPixmap()
                if not pixmap.isNull():
                    union = union.united(QRegion(pixmap.mask()))
        if union.isEmpty():
            return None
        self._native_regions[name] = union
        return union

    def _apply_input_mask(self) -> None:
        """Apply a static union silhouette, refreshed only on GIF/size changes."""
        if not self.precise_hit_area:
            self.clearMask()
            return
        name = self.current_gif
        region = self._native_region(name)
        base = self._native_sizes.get(name)
        if region is None or base is None or base.isEmpty():
            self.clearMask()
            return
        target = self._scaled_size(name)
        transform = QTransform()
        transform.scale(target.width() / base.width(), target.height() / base.height())
        scaled = transform.map(region)
        # Grow one pixel outward so smoothed semi-transparent edges aren't clipped.
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            scaled = scaled.united(scaled.translated(dx, dy))
        self.setMask(scaled)

    def _on_screen_added(self, screen) -> None:
        screen.availableGeometryChanged.connect(self._on_screen_layout_changed)
        self._on_screen_layout_changed()

    def _on_screen_layout_changed(self, *_args) -> None:
        QTimer.singleShot(0, self._ensure_visible_on_screen)

    def _ensure_visible_on_screen(self) -> None:
        self.sync_anchor_from_pos()
        corrected = self._clamp_anchor(self.anchor, self.width(), self.height())
        if corrected != self.anchor:
            self.anchor = corrected
            self.move(self.anchor + self.offset_for(self.current_gif))
            self.save_settings()

    def _place_initial(self, settings: dict) -> None:
        screen = QApplication.primaryScreen().availableGeometry()
        w = int(BASE_W * self.scale)
        h = int(BASE_H * self.scale)
        default_x = screen.right() - w - 40
        default_y = screen.bottom() - h - 40
        x = bounded_int(settings.get("x"), default_x, -1_000_000, 1_000_000)
        y = bounded_int(settings.get("y"), default_y, -1_000_000, 1_000_000)
        self.anchor = QPoint(x, y)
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
        data = mapping_value(self.offsets.get(name))
        x = bounded_float(data.get("x"), 0.0, -1_000_000.0, 1_000_000.0)
        y = bounded_float(data.get("y"), 0.0, -1_000_000.0, 1_000_000.0)
        return QPoint(int(x * self.scale), int(y * self.scale))

    def set_gif(self, name: str, force: bool = False) -> None:
        drawing_gifs = (*DRAW_ANIMS, DRAW_HOLD, DRAW_EXPECT)
        if not force and self.busy and name not in drawing_gifs:
            return
        movie = self._movies.get(name)
        if movie is None:
            log.error("Animation is unavailable: %s", name)
            return

        old = self.label.movie()
        if old is not None and old is not movie:
            old.stop()

        self.current_gif = name
        if self._native_sizes.get(name) is None:
            frame = movie.currentPixmap()
            if frame.isNull():
                movie.jumpToFrame(0)
                frame = movie.currentPixmap()
            if not frame.isNull():
                self._native_sizes[name] = frame.size()
        target = self._scaled_size(name)
        movie.setScaledSize(target)

        self.label.setMovie(movie)
        self.label.resize(target)
        self.resize(target)
        off = self.offset_for(name)
        self.move(self.anchor + off)
        movie.start()
        self._apply_input_mask()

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
                "auto_draw_min_min": self.auto_draw_min_min,
                "auto_draw_max_min": self.auto_draw_max_min,
                "welcome_back": self.welcome_back,
                "rest_reminder": self.rest_reminder,
                "rest_interval_min": self.rest_interval_min,
                "quiet_mode": self.quiet_mode,
                "launch_greeting": self.launch_greeting,
                "precise_hit_area": self.precise_hit_area,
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
        self.state = PetState.IDLE
        self.set_gif(IDLE, force=True)
        self.save_settings()

    def _maybe_idle_fidget(self) -> None:
        if self.quiet_mode or self.busy or self.dragging or self.current_gif != IDLE:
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
        if delta > 0:
            self.set_scale(self.scale + SCALE_STEP)
        else:
            self.set_scale(self.scale - SCALE_STEP)
        event.accept()

    def _on_click(self) -> None:
        reaction = random.choice(CLICK_REACTIONS)
        self.set_gif(reaction, force=True)
        QTimer.singleShot(2200, lambda: self._return_idle_if_idle(reaction))

    def _show_menu(self, global_pos: QPoint) -> None:
        menu = PetMenu(self)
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

    def copy_diagnostics(self) -> None:
        QApplication.clipboard().setText(diagnostic_text())
        self._announce("诊断信息已复制到剪贴板", hold_ms=2200)

    def start_drawing(self) -> None:
        if self.busy:
            return
        self.state = PetState.DRAW_HOLD
        self._note_interaction()
        self.set_gif(DRAW_HOLD, force=True)
        QTimer.singleShot(900, self._drawing_expect)

    def _drawing_expect(self) -> None:
        if self.state is not PetState.DRAW_HOLD:
            return
        self.state = PetState.DRAW_EXPECT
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
        if self.state is not PetState.DRAW_EXPECT:
            return
        self.state = PetState.DRAW_PAINT
        anim = random.choice(DRAW_ANIMS)
        movie = self._movies.get(anim)
        if movie is None:
            log.error("Drawing animation is unavailable: %s", anim)
            self.state = PetState.IDLE
            self.set_gif(IDLE, force=True)
            return
        duration = self._estimate_movie_ms(movie)
        self.set_gif(anim, force=True)
        QTimer.singleShot(duration, self._drawing_finish)

    def _drawing_finish(self) -> None:
        if self.state is not PetState.DRAW_PAINT:
            return
        pics = (
            sorted(PIC_DIR.glob("*.png"))
            + sorted(PIC_DIR.glob("*.jpg"))
            + sorted(PIC_DIR.glob("*.jpeg"))
        )
        if pics:
            path = random.choice(pics)
            pm = QPixmap(str(path))
            if not pm.isNull():
                if self._artwork is not None:
                    self._artwork.close()
                self._artwork = ArtworkPopup(pm, always_on_top=self.always_on_top)
                self._artwork.show()
        self.state = PetState.IDLE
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
