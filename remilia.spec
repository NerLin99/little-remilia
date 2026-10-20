# -*- mode: python ; coding: utf-8 -*-
import ast
from pathlib import Path

from PyInstaller.building.datastruct import TOC

block_cipher = None
root = Path(SPECPATH)


def _read_version(package_root: Path) -> str:
    """Read remilia.__version__ without importing the package."""
    init_file = package_root / "remilia" / "__init__.py"
    module = ast.parse(init_file.read_text(encoding="utf-8"), filename=str(init_file))
    for node in module.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__version__":
                value = ast.literal_eval(node.value)
                if isinstance(value, str) and value:
                    return value
    raise SystemExit(f"Could not read __version__ from {init_file}")


version = _read_version(root)

# Python modules the pet never imports. This does not remove Qt plugins.
_EXCLUDED_MODULES = [
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtQuickControls2",
    "PySide6.QtVirtualKeyboard",
]

# libqpdf and the virtual-keyboard plugin are what actually pull in
# QtPdf, QtQml, QtQuick, and QtVirtualKeyboard. QtGui still needs
# QtDBus; QtNetwork stays because the TLS plugins link it.
_UNUSED_QT_MARKERS = (
    "QtPdf",
    "QtQml",
    "QtQuick",
    "QtVirtualKeyboard",
    "libqpdf",
    "libqtvirtualkeyboardplugin",
)


def _without_unused_qt(entries):
    kept = []
    for entry in entries:
        label = " ".join(str(part) for part in entry[:2])
        if any(marker in label for marker in _UNUSED_QT_MARKERS):
            continue
        kept.append(entry)
    return TOC(kept)


a = Analysis(
    ["main.py"],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "assets"), "assets"),
        (str(root / "offsets.json"), "."),
    ],
    hiddenimports=["AppKit", "objc", "Foundation"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=_EXCLUDED_MODULES,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
a.binaries = _without_unused_qt(a.binaries)
a.datas = _without_unused_qt(a.datas)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Remilia",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(root / "build_icons" / "AppIcon.icns"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Remilia",
)

app = BUNDLE(
    coll,
    name="Remilia.app",
    icon=str(root / "build_icons" / "AppIcon.icns"),
    bundle_identifier="com.zanyzebra.remilia-pet",
    info_plist={
        "CFBundleName": "Remilia",
        "CFBundleDisplayName": "Remilia",
        "CFBundleShortVersionString": version,
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": "13.0",
        "NSHighResolutionCapable": True,
        "LSUIElement": True,
        "NSPrincipalClass": "NSApplication",
    },
)
