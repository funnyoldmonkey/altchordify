"""GitHub Releases tag-based update checker and silent in-app self-updater."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from packaging.version import InvalidVersion, Version

from altchordify.paths import get_temp_dir

GITHUB_OWNER = "funnyoldmonkey"
GITHUB_REPO = "altchordify"
GITHUB_LATEST_RELEASE_API = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases"

ProgressCallback = Callable[[float, str], None]


@dataclass(slots=True)
class UpdateInfo:
    current_version: str
    latest_version: str
    tag_name: str
    release_notes: str
    installer_url: str | None
    installer_name: str | None
    portable_url: str | None
    portable_name: str | None
    html_url: str
    update_available: bool


def _normalize_version(tag: str) -> str:
    return tag.strip().lstrip("vV")


def _is_newer_version(latest: str, current: str) -> bool:
    try:
        return Version(_normalize_version(latest)) > Version(_normalize_version(current))
    except InvalidVersion:
        return _normalize_version(latest) != _normalize_version(current)


def parse_release_payload(payload: dict, current_version: str) -> UpdateInfo:
    """Parse GitHub Releases JSON payload into structured UpdateInfo."""
    tag_name = str(payload.get("tag_name") or "").strip()
    latest_version = _normalize_version(tag_name) or current_version
    release_notes = str(payload.get("body") or "").strip() or "No release notes provided."
    html_url = str(payload.get("html_url") or GITHUB_RELEASES_URL)

    installer_url: str | None = None
    installer_name: str | None = None
    portable_url: str | None = None
    portable_name: str | None = None

    for asset in payload.get("assets") or []:
        name = str(asset.get("name") or "")
        url = str(asset.get("browser_download_url") or "")
        if not name or not url:
            continue
        low = name.lower()
        if low.endswith(".exe"):
            # Prefer explicit versioned Setup exe over -Latest alias if both exist
            if installer_url is None or ("latest" not in low and "setup" in low):
                installer_url = url
                installer_name = name
        elif low.endswith(".zip") and ("unpacked" in low or "portable" in low):
            if portable_url is None:
                portable_url = url
                portable_name = name

    update_available = bool(tag_name) and _is_newer_version(latest_version, current_version)
    return UpdateInfo(
        current_version=_normalize_version(current_version),
        latest_version=latest_version,
        tag_name=tag_name or f"v{current_version}",
        release_notes=release_notes,
        installer_url=installer_url,
        installer_name=installer_name,
        portable_url=portable_url,
        portable_name=portable_name,
        html_url=html_url,
        update_available=update_available,
    )


def check_for_updates(current_version: str, timeout: float = 10.0) -> UpdateInfo:
    """Query GitHub Releases latest tag and return UpdateInfo."""
    req = urllib.request.Request(
        GITHUB_LATEST_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"AltChordify/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return parse_release_payload(payload, current_version)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            # Repository has no published releases yet
            return UpdateInfo(
                current_version=_normalize_version(current_version),
                latest_version=_normalize_version(current_version),
                tag_name=f"v{_normalize_version(current_version)}",
                release_notes="",
                installer_url=None,
                installer_name=None,
                portable_url=None,
                portable_name=None,
                html_url=GITHUB_RELEASES_URL,
                update_available=False,
            )
        raise


def is_installed_app() -> bool:
    """Return True if running as a frozen app installed via Inno Setup."""
    if not getattr(sys, "frozen", False):
        return False
    app_dir = Path(sys.executable).resolve().parent
    return (app_dir / "unins000.exe").is_file()


def is_frozen_portable() -> bool:
    """Return True if running as the unpacked portable executable (not Inno-installed)."""
    return bool(getattr(sys, "frozen", False)) and not is_installed_app()


def download_update_asset(
    url: str,
    filename: str,
    progress_cb: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """Stream-download an update installer or portable zip into temp/updates."""
    updates_dir = get_temp_dir() / "updates"
    updates_dir.mkdir(parents=True, exist_ok=True)
    target_path = updates_dir / filename
    part_path = updates_dir / f"{filename}.part"

    req = urllib.request.Request(url, headers={"User-Agent": "AltChordify-Updater/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            downloaded = 0
            with open(part_path, "wb") as f:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        raise InterruptedError("Update download cancelled.")
                    buf = resp.read(262144)
                    if not buf:
                        break
                    f.write(buf)
                    downloaded += len(buf)
                    if progress_cb:
                        if total > 0:
                            pct = min(99.0, 100.0 * downloaded / total)
                            mb_d = downloaded / (1024 * 1024)
                            mb_t = total / (1024 * 1024)
                            progress_cb(pct, f"Downloading update ({mb_d:.1f} / {mb_t:.1f} MB)...")
                        else:
                            mb_d = downloaded / (1024 * 1024)
                            progress_cb(50.0, f"Downloading update ({mb_d:.1f} MB)...")
        part_path.replace(target_path)
        if progress_cb:
            progress_cb(100.0, "Download complete. Preparing installation...")
        return target_path
    except Exception:
        part_path.unlink(missing_ok=True)
        raise


def build_update_script(
    downloaded_file: Path,
    target_dir: Path,
    exe_name: str,
    is_portable_zip: bool,
    current_pid: int,
    preserve_dir: bool = True,
) -> str:
    """Generate a Windows batch script that waits for exit, applies update, and relaunches."""
    dl_str = str(downloaded_file)
    dir_str = str(target_dir)
    exe_str = str(target_dir / exe_name)
    stage_dir = str(downloaded_file.parent / "staging")

    lines = [
        "@echo off",
        "setlocal enabledelayedexpansion",
        f"set TARGET_PID={current_pid}",
        "set /a TRIES=0",
        ":wait_loop",
        'tasklist /FI "PID eq %TARGET_PID%" 2>NUL | find "%TARGET_PID%" >NUL',
        "if not errorlevel 1 (",
        "    set /a TRIES+=1",
        "    if !TRIES! GEQ 40 goto proceed",
        "    timeout /t 1 /nobreak >NUL",
        "    goto wait_loop",
        ")",
        ":proceed",
        "timeout /t 1 /nobreak >NUL",
    ]

    if is_portable_zip:
        lines.extend(
            [
                f'if exist "{stage_dir}" rmdir /s /q "{stage_dir}"',
                f'mkdir "{stage_dir}"',
                f'powershell -NoProfile -ExecutionPolicy Bypass -Command "Expand-Archive -LiteralPath \'{dl_str}\' -DestinationPath \'{stage_dir}\' -Force"',
                f'robocopy "{stage_dir}" "{dir_str}" /E /IS /IT /R:5 /W:1 >NUL',
                f'rmdir /s /q "{stage_dir}"',
                f'del /f /q "{dl_str}" >NUL 2>&1',
                f'if exist "{exe_str}" start "" "{exe_str}"',
            ]
        )
    else:
        dir_arg = f' /DIR="{dir_str}"' if preserve_dir else ""
        lines.extend(
            [
                f'"{dl_str}" /SILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS{dir_arg}',
                f'del /f /q "{dl_str}" >NUL 2>&1',
                f'if exist "{exe_str}" start "" "{exe_str}"',
            ]
        )

    lines.append('(goto) 2>nul & del "%~f0"')
    return "\r\n".join(lines) + "\r\n"


def launch_in_app_update(downloaded_file: Path, is_portable_zip: bool) -> Path:
    """Write and spawn the detached self-update script; caller should exit immediately."""
    frozen = bool(getattr(sys, "frozen", False))
    if frozen:
        target_dir = Path(sys.executable).resolve().parent
        exe_name = Path(sys.executable).name
        preserve_dir = True
    else:
        local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        target_dir = Path(local_app) / "Programs" / "AltChordify"
        exe_name = "AltChordify.exe"
        preserve_dir = False

    script_content = build_update_script(
        downloaded_file=downloaded_file,
        target_dir=target_dir,
        exe_name=exe_name,
        is_portable_zip=is_portable_zip,
        current_pid=os.getpid(),
        preserve_dir=preserve_dir,
    )
    script_path = downloaded_file.parent / "apply_update.cmd"
    script_path.write_text(script_content, encoding="utf-8")

    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW

    subprocess.Popen(
        ["cmd.exe", "/c", str(script_path)],
        creationflags=creation_flags,
        close_fds=True,
    )
    return script_path
