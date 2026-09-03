"""Central logging configuration."""
from __future__ import annotations

import logging
from pathlib import Path


def log_file() -> Path:
    base = Path.home() / "Library" / "Application Support" / "Remilia"
    base.mkdir(parents=True, exist_ok=True)
    return base / "remilia.log"


def configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(log_file(), encoding="utf-8")],
    )
