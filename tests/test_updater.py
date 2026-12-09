"""Tests for GitHub Releases tag update parser, offline 404 handling, and update script builder."""

from __future__ import annotations

import io
import urllib.error
from pathlib import Path

from altchordify.updater import build_update_script, check_for_updates, parse_release_payload


def test_parse_release_payload_detects_newer_version() -> None:
    payload = {
        "tag_name": "v1.0.2",
        "body": "Improved chord timing and added dark emerald splash screen.",
        "html_url": "https://github.com/funnyoldmonkey/altchordify/releases/tag/v1.0.2",
        "assets": [
            {
                "name": "AltChordify-Setup-Latest.exe",
                "browser_download_url": "https://example.com/AltChordify-Setup-Latest.exe",
            },
            {
                "name": "AltChordify-Setup-v1.0.2.exe",
                "browser_download_url": "https://example.com/AltChordify-Setup-v1.0.2.exe",
            },
            {
                "name": "AltChordify-v1.0.2-windows-unpacked.zip",
                "browser_download_url": "https://example.com/AltChordify-v1.0.2-windows-unpacked.zip",
            },
        ],
    }
    info = parse_release_payload(payload, "1.0.0")
    assert info.update_available is True
    assert info.latest_version == "1.0.2"
    assert info.tag_name == "v1.0.2"
    assert info.installer_name == "AltChordify-Setup-v1.0.2.exe"
    assert info.portable_name == "AltChordify-v1.0.2-windows-unpacked.zip"


def test_parse_release_payload_same_or_older_version() -> None:
    payload = {"tag_name": "v1.0.0", "assets": []}
    info = parse_release_payload(payload, "1.0.0")
    assert info.update_available is False

    older = parse_release_payload({"tag_name": "v1.0.9", "assets": []}, "1.0.10")
    assert older.update_available is False


def test_check_for_updates_handles_404_gracefully(monkeypatch) -> None:
    def _fake_urlopen(req, timeout=10.0):
        raise urllib.error.HTTPError(
            req.full_url, 404, "Not Found", hdrs=None, fp=io.BytesIO(b"")
        )

    monkeypatch.setattr("urllib.request.urlopen", _fake_urlopen)
    info = check_for_updates("1.0.0")
    assert info.update_available is False
    assert info.latest_version == "1.0.0"


def test_build_update_script_installer_and_portable(tmp_path: Path) -> None:
    installer_script = build_update_script(
        downloaded_file=tmp_path / "AltChordify-Setup-v1.0.2.exe",
        target_dir=Path(r"C:\Program Files\AltChordify"),
        exe_name="AltChordify.exe",
        is_portable_zip=False,
        current_pid=4321,
        preserve_dir=True,
    )
    assert "TARGET_PID=4321" in installer_script
    assert "/SILENT /SUPPRESSMSGBOXES /NORESTART" in installer_script
    assert '/DIR="C:\\Program Files\\AltChordify"' in installer_script

    zip_script = build_update_script(
        downloaded_file=tmp_path / "AltChordify-v1.0.2-windows-unpacked.zip",
        target_dir=tmp_path / "unpacked",
        exe_name="AltChordify.exe",
        is_portable_zip=True,
        current_pid=9876,
    )
    assert "Expand-Archive" in zip_script
    assert "robocopy" in zip_script
