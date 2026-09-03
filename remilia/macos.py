"""macOS native integration: Qt plugin path, Space pinning, lock observer."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)


def ensure_qt_plugin_path() -> None:
    """Relocate Qt plugins off iCloud paths (spaces / '~' break discovery)."""
    try:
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
        log.warning("Failed to relocate Qt plugins", exc_info=True)


def apply_mac_pin_all_spaces(
    widget,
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
            from PySide6.QtCore import Qt

            widget.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(enabled))
            widget.show()
            # Do not call raise_() — it makes the window key and steals focus.
        except Exception:
            log.debug("setWindowFlag/show failed", exc_info=True)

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
                    log.debug("orderFrontRegardless failed", exc_info=True)
    except Exception:
        log.warning("apply_mac_pin_all_spaces failed", exc_info=True)


def configure_mac_accessory() -> None:
    """Run as accessory app (no Dock bounce / focus steal)."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSApp, NSApplicationActivationPolicyAccessory

        NSApp.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    except Exception:
        log.warning("configure_mac_accessory failed", exc_info=True)


def resign_key_quietly() -> None:
    """Stop keeping app activation after drag/click so other apps stay usable."""
    if sys.platform != "darwin":
        return
    try:
        from PySide6.QtWidgets import QApplication
        from AppKit import NSApp

        if QApplication.activePopupWidget() or QApplication.activeModalWidget():
            return
        key = NSApp.keyWindow()
        if key is not None:
            key.resignKeyWindow()
        main = NSApp.mainWindow()
        if main is not None:
            main.resignMainWindow()
    except Exception:
        log.debug("resign_key_quietly failed", exc_info=True)


try:
    if sys.platform == "darwin":
        from Foundation import NSObject

        class ScreenLockObserver(NSObject):
            """Forwards macOS lock / wake notifications to the pet."""

            pet = None

            def screenLocked_(self, _notification):
                if self.pet is not None:
                    self.pet._on_screen_locked()

            def screenUnlocked_(self, _notification):
                if self.pet is not None:
                    self.pet._on_screen_unlocked()

            def systemDidWake_(self, _notification):
                if self.pet is not None:
                    self.pet._on_system_wake()

    else:
        ScreenLockObserver = None  # type: ignore
except Exception:
    ScreenLockObserver = None  # type: ignore


def install_lock_observer(pet):
    """Register for macOS lock / unlock / wake notifications."""
    if sys.platform != "darwin" or ScreenLockObserver is None:
        return None
    try:
        from AppKit import NSWorkspace, NSWorkspaceDidWakeNotification
        from Foundation import NSDistributedNotificationCenter

        obs = ScreenLockObserver.alloc().init()
        obs.pet = pet
        dist = NSDistributedNotificationCenter.defaultCenter()
        dist.addObserver_selector_name_object_(
            obs, "screenLocked:", "com.apple.screenIsLocked", None
        )
        dist.addObserver_selector_name_object_(
            obs, "screenUnlocked:", "com.apple.screenIsUnlocked", None
        )
        NSWorkspace.sharedWorkspace().notificationCenter().addObserver_selector_name_object_(
            obs, "systemDidWake:", NSWorkspaceDidWakeNotification, None
        )
        return obs
    except Exception:
        log.warning("install_lock_observer failed", exc_info=True)
        return None


def remove_lock_observer(obs) -> None:
    """Unregister the lock observer (must be called on shutdown)."""
    if obs is None or sys.platform != "darwin":
        return
    try:
        from AppKit import NSWorkspace, NSWorkspaceDidWakeNotification
        from Foundation import NSDistributedNotificationCenter

        dist = NSDistributedNotificationCenter.defaultCenter()
        dist.removeObserver_name_object_(obs, "com.apple.screenIsLocked", None)
        dist.removeObserver_name_object_(obs, "com.apple.screenIsUnlocked", None)
        NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(obs)
    except Exception:
        log.debug("remove_lock_observer failed", exc_info=True)
