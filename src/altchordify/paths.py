"""Path resolution for bundled resources, model cache, and temporary files."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path


def get_base_dir() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[2]


def resource_path(rel_path: str) -> Path:
    return get_base_dir() / rel_path


def get_app_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data) / "AltChordify"
    else:
        base = Path.home() / ".altchordify"
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_models_dir() -> Path:
    models_dir = get_app_data_dir() / "models"
    (models_dir / "separator").mkdir(parents=True, exist_ok=True)
    (models_dir / "whisper").mkdir(parents=True, exist_ok=True)
    return models_dir


def get_temp_dir() -> Path:
    tmp = Path(tempfile.gettempdir()) / "AltChordify"
    tmp.mkdir(parents=True, exist_ok=True)
    return tmp
