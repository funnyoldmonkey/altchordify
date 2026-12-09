"""Version resolution from VERSION file (dev or PyInstaller frozen bundle)."""

from __future__ import annotations

import sys
from pathlib import Path


def get_version() -> str:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / "VERSION")
    candidates.append(Path(__file__).resolve().parents[2] / "VERSION")
    candidates.append(Path.cwd() / "VERSION")

    for candidate in candidates:
        if candidate.is_file():
            text = candidate.read_text(encoding="utf-8").strip()
            if text:
                return text
    return "1.0.0"
