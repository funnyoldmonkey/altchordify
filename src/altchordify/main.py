"""Entry point for AltChordify (3.8s splash screen, GUI, tray persistence, and --self-test)."""

from __future__ import annotations

import ctypes
import sys
import traceback

import numpy as np


def _safe_log(line: str) -> None:
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except Exception:
            pass


def _run_self_test() -> int:
    """Verify bundled imports, assets, version, and DSP chord/key pipeline without GUI."""
    from altchordify import APP_NAME, __version__
    from altchordify.formatter.chord_sheet import format_chord_sheet
    from altchordify.models import LanguageMode, LyricLine, LyricWord
    from altchordify.music.chord_detector import detect_key_and_chords
    from altchordify.music.features import extract_acoustic_features
    from altchordify.paths import get_temp_dir, resource_path
    from altchordify.updater import parse_release_payload

    log_path = get_temp_dir() / "self_test.log"
    try:
        for rel in ("VERSION", "LICENSE", "assets/logo.png", "assets/icon.ico"):
            p = resource_path(rel)
            if not p.is_file():
                raise FileNotFoundError(f"Missing bundled resource: {p}")

        # Quick updater payload sanity check
        upd = parse_release_payload(
            {
                "tag_name": "v99.0.0",
                "assets": [
                    {
                        "name": "AltChordify-Setup-v99.0.0.exe",
                        "browser_download_url": "https://example.com/setup.exe",
                    }
                ],
            },
            __version__,
        )
        assert upd.update_available and upd.installer_url == "https://example.com/setup.exe"

        # Quick synthetic G -> C -> G -> D -> G chord sanity check
        sr = 22050
        chord_freqs = [
            (196.00, 246.94, 293.66),  # G
            (261.63, 329.63, 392.00),  # C
            (196.00, 246.94, 293.66),  # G
            (146.83, 185.00, 220.00),  # D
            (196.00, 246.94, 293.66),  # G
        ]
        segments = []
        t_seg = np.arange(int(1.6 * sr), dtype=np.float32) / sr
        env = np.minimum(1.0, t_seg / 0.04) * np.minimum(1.0, (1.6 - t_seg) / 0.05)
        for freqs in chord_freqs:
            sig = np.zeros_like(t_seg)
            for f in freqs:
                for h in range(1, 5):
                    sig += (0.55 ** (h - 1)) * np.sin(2.0 * np.pi * (f * h) * t_seg)
            segments.append((sig * env).astype(np.float32))
        audio = np.concatenate(segments)
        audio = audio / (np.max(np.abs(audio)) + 1e-8) * 0.8

        features = extract_acoustic_features(audio, sr=sr)
        key_name, chords = detect_key_and_chords(features)
        sheet = format_chord_sheet(
            title="SelfTest",
            key=key_name,
            tempo_bpm=features.tempo_bpm,
            language=LanguageMode.ENGLISH.value,
            chords=chords,
            lyric_lines=[
                LyricLine(
                    start=0.0,
                    end=1.2,
                    words=[LyricWord(0.0, 0.6, "Amazing"), LyricWord(0.6, 1.2, "Grace...")],
                    text="Amazing Grace...",
                )
            ],
        )
        assert key_name == "G Major", f"Unexpected self-test key: {key_name}"
        assert "G\nAmazing Grace..." in sheet, f"Unexpected sheet format:\n{sheet}"
        msg = f"{APP_NAME} v{__version__} self-test passed (Key={key_name}, Chords={[c.label for c in chords]})"
        log_path.write_text(msg + "\n", encoding="utf-8")
        _safe_log(msg)
        return 0
    except Exception:
        err = traceback.format_exc()
        try:
            log_path.write_text(err, encoding="utf-8")
        except Exception:
            pass
        _safe_log(err)
        return 1


def main() -> int:
    if "--self-test" in sys.argv:
        return _run_self_test()

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    from altchordify import APP_NAME, __version__
    from altchordify.paths import resource_path
    from altchordify.ui.main_window import MainWindow
    from altchordify.ui.splash import SplashScreen
    from altchordify.ui.theme import GREEN_THEME_QSS

    # Ensure Windows taskbar uses AltChordify's icon instead of python.exe
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                f"AltChordify.App.{__version__}"
            )
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyleSheet(GREEN_THEME_QSS)
    if QSystemTrayIcon.isSystemTrayAvailable():
        app.setQuitOnLastWindowClosed(False)

    icon_file = resource_path("assets/icon.ico")
    if icon_file.is_file():
        app.setWindowIcon(QIcon(str(icon_file)))

    win = MainWindow()
    if icon_file.is_file():
        win.setWindowIcon(QIcon(str(icon_file)))

    splash = SplashScreen(duration_ms=3800)

    def _show_main() -> None:
        splash.close()
        win.show()
        win.raise_()
        win.activateWindow()

    splash.finished.connect(_show_main)
    splash.start()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
