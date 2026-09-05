"""Asset names and validation that do not depend on Qt."""
from __future__ import annotations

import json
import math
from pathlib import Path

IDLE = "idle.gif"
EXPRESSIONS = ("idle.gif", "smug.gif", "think.gif", "expect.gif")
CLICK_REACTIONS = ("smug.gif", "think.gif", "expect.gif")
DRAW_HOLD = "pen_idle.gif"
DRAW_EXPECT = "expect.gif"
DRAW_ANIMS = ("draw_continuous.gif", "draw_intermittent.gif")
REQUIRED_GIFS = tuple(
    dict.fromkeys((*EXPRESSIONS, *CLICK_REACTIONS, DRAW_HOLD, DRAW_EXPECT, *DRAW_ANIMS))
)


def _has_signature(path: Path, signatures: tuple[bytes, ...]) -> bool:
    try:
        with path.open("rb") as file:
            header = file.read(max(map(len, signatures)))
    except OSError:
        return False
    return any(header.startswith(signature) for signature in signatures)


def _valid_coordinate(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    return -1_000_000 <= value <= 1_000_000


def validate_resources(app_dir: Path) -> list[str]:
    """Return user-facing problems for required bundled assets."""
    problems: list[str] = []
    gif_dir = app_dir / "assets" / "gif"
    pic_dir = app_dir / "assets" / "pics"
    offsets_path = app_dir / "offsets.json"

    for name in REQUIRED_GIFS:
        path = gif_dir / name
        if not path.is_file():
            problems.append(f"缺少动画：assets/gif/{name}")
        elif not _has_signature(path, (b"GIF87a", b"GIF89a")):
            problems.append(f"动画文件损坏：assets/gif/{name}")

    artworks = (
        sorted(pic_dir.glob("*.png"))
        + sorted(pic_dir.glob("*.jpg"))
        + sorted(pic_dir.glob("*.jpeg"))
    )
    if not artworks:
        problems.append("缺少画作：assets/pics/ 中没有 PNG 或 JPEG 文件")
    else:
        valid_artworks = [
            path
            for path in artworks
            if _has_signature(path, (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"))
        ]
        if not valid_artworks:
            problems.append("画作文件损坏：assets/pics/ 中没有可识别的图片")

    try:
        offsets = json.loads(offsets_path.read_text(encoding="utf-8"))
        if not isinstance(offsets, dict):
            raise ValueError("root is not an object")
        missing_offsets = [name for name in REQUIRED_GIFS if name not in offsets]
        if missing_offsets:
            problems.append("offsets.json 缺少条目：" + "、".join(missing_offsets))
        invalid_offsets = []
        for name in REQUIRED_GIFS:
            if name not in offsets:
                continue
            value = offsets.get(name)
            if not isinstance(value, dict):
                invalid_offsets.append(name)
                continue
            coordinates = (value.get("x"), value.get("y"))
            if not all(_valid_coordinate(coordinate) for coordinate in coordinates):
                invalid_offsets.append(name)
        if invalid_offsets:
            problems.append(
                "offsets.json 坐标无效：" + "、".join(dict.fromkeys(invalid_offsets))
            )
    except FileNotFoundError:
        problems.append("缺少资源配置：offsets.json")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
        problems.append("资源配置损坏：offsets.json")

    return problems
