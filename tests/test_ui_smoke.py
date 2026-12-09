"""PySide6 UI smoke tests (splash, footer attribution, tray close, updater dialog, and export)."""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication

from altchordify.models import AnalysisResult, ChordSegment, LanguageMode, LyricLine, LyricWord
from altchordify.ui.main_window import MainWindow
from altchordify.ui.splash import SplashScreen
from altchordify.ui.update_dialog import UpdateDialog
from altchordify.updater import UpdateInfo


def test_main_window_controls_attribution_and_export(tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    win = MainWindow()

    # Footer attribution & check updates button
    assert win.lbl_attribution.text() == "Built by Jall Fiel"
    assert win.btn_check_updates.text() == "Check Updates"

    # Default language is English -> accuracy profile visible
    assert win.lang_selector.selected_language() == LanguageMode.ENGLISH.value
    assert not win.lbl_accuracy.isHidden()
    assert not win.combo_accuracy.isHidden()
    assert len(win.stepper._pills) == 6

    # Switching to Other hides accuracy selector and removes Lyrics stage pill
    win.lang_selector.set_language(LanguageMode.OTHER.value)
    assert win.lang_selector.selected_language() == LanguageMode.OTHER.value
    assert win.lbl_accuracy.isHidden()
    assert win.combo_accuracy.isHidden()
    assert len(win.stepper._pills) == 5

    # Switch back to English and verify YouTube URL validation
    win.lang_selector.set_language(LanguageMode.ENGLISH.value)
    win.txt_youtube.setText("not a url")
    assert not win.btn_analyze.isEnabled()
    win.txt_youtube.setText("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    assert win.btn_analyze.isEnabled()

    # Display mock result and test transposition + viewer raw text
    res = AnalysisResult(
        title="Amazing Grace",
        source="demo.wav",
        language=LanguageMode.ENGLISH.value,
        key="G Major",
        tempo_bpm=90.0,
        duration=4.0,
        chords=[ChordSegment(0.0, 2.0, "G"), ChordSegment(2.0, 4.0, "C")],
        lyric_lines=[
            LyricLine(
                start=0.0,
                end=3.8,
                words=[LyricWord(0.0, 1.8, "Amazing"), LyricWord(2.0, 3.8, "grace")],
                text="Amazing grace",
            )
        ],
        unique_chords=["G", "C"],
        formatted_text="Title: Amazing Grace\nKey: G Major\n\nG       C\nAmazing grace\n",
        separation_used="mdx-net",
    )
    win.display_result(res)
    assert win.badge_key.text() == "Key: G Major"
    assert win.btn_save.isEnabled()

    win.btn_trans_up.click()
    assert win.badge_key.text() in ("Key: G# Major", "Key: Ab Major")
    win.btn_trans_up.click()
    assert win.badge_key.text() == "Key: A Major"
    assert "A       D\nAmazing grace" in win.viewer.raw_text()

    # Verify close-to-tray behavior when tray minimization is active
    win.show()
    win._can_minimize_to_tray = lambda: True  # simulate tray icon visible in headless test
    ev = QCloseEvent()
    win.closeEvent(ev)
    assert not ev.isAccepted()
    assert not win.isVisible()

    # Force quit closes cleanly
    win._force_quit = True
    ev_quit = QCloseEvent()
    win.closeEvent(ev_quit)
    assert ev_quit.isAccepted()
    app.processEvents()


def test_splash_screen_and_update_dialog() -> None:
    app = QApplication.instance() or QApplication([])
    splash = SplashScreen(duration_ms=120)
    assert "Built by Jall Fiel" in splash.lbl_attribution.text()

    done_flag = []
    splash.finished.connect(lambda: done_flag.append(True))
    splash.start()
    QTimer.singleShot(250, app.quit)
    app.exec()
    assert done_flag == [True]
    splash.close()

    info = UpdateInfo(
        current_version="1.0.0",
        latest_version="1.0.5",
        tag_name="v1.0.5",
        release_notes="New features and accuracy upgrades.",
        installer_url="https://example.com/AltChordify-Setup-v1.0.5.exe",
        installer_name="AltChordify-Setup-v1.0.5.exe",
        portable_url=None,
        portable_name=None,
        html_url="https://github.com/funnyoldmonkey/altchordify/releases/tag/v1.0.5",
        update_available=True,
    )
    dlg = UpdateDialog(info)
    assert "New features" in dlg.txt_notes.toPlainText()
    assert dlg.btn_install.isEnabled()
    dlg.close()
