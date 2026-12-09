"""Main desktop window for AltChordify with system tray protection, footer attribution, and in-app updater."""

from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from altchordify import APP_NAME, __version__
from altchordify.audio.loader import is_youtube_url
from altchordify.formatter.chord_sheet import format_transposed_result
from altchordify.models import AccuracyProfile, AnalysisConfig, AnalysisResult, LanguageMode, ProgressUpdate
from altchordify.paths import resource_path
from altchordify.ui.update_dialog import UpdateCheckWorker, UpdateDialog
from altchordify.ui.widgets import (
    ChordSheetViewer,
    DropZoneWidget,
    LanguageSelectorWidget,
    StageStepperWidget,
)
from altchordify.ui.worker import AnalysisWorker
from altchordify.updater import UpdateInfo


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .")
    return cleaned or "AltChordify_Output"


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{__version__}")
        self.resize(980, 880)
        self.setMinimumSize(820, 680)

        self._worker: AnalysisWorker | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._pending_update: UpdateInfo | None = None
        self._manual_update_check: bool = False
        self._result: AnalysisResult | None = None
        self._transpose_steps: int = 0
        self._elapsed_seconds: int = 0
        self._force_quit: bool = False
        self._notified_tray_once: bool = False

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_tick_timer)

        self._build_ui()
        self._setup_tray()
        self._on_language_changed(LanguageMode.ENGLISH.value)

        # Auto-check GitHub Releases on launch (skip in offscreen headless tests)
        if (
            os.environ.get("ALTCHORDIFY_DISABLE_AUTO_UPDATE") != "1"
            and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
        ):
            QTimer.singleShot(1500, lambda: self.check_for_updates(manual=False))

    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("CentralRoot")
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.setCentralWidget(central)

        scroll = QScrollArea(central)
        scroll.setWidgetResizable(True)
        central_layout.addWidget(scroll, 1)

        root = QWidget()
        root.setObjectName("ScrollContainer")
        scroll.setWidget(root)

        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(24, 20, 24, 20)
        main_layout.setSpacing(16)

        # Header
        header_row = QHBoxLayout()
        header_row.setSpacing(14)

        lbl_logo = QLabel()
        logo_file = resource_path("assets/logo.png")
        if logo_file.is_file():
            pix = QPixmap(str(logo_file)).scaled(
                52, 52, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            lbl_logo.setPixmap(pix)
        lbl_logo.setFixedSize(54, 54)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title_top = QHBoxLayout()
        title_top.setSpacing(10)
        lbl_title = QLabel(APP_NAME)
        lbl_title.setObjectName("AppTitle")
        lbl_ver = QLabel(f"v{__version__}")
        lbl_ver.setObjectName("VersionBadge")
        title_top.addWidget(lbl_title)
        title_top.addWidget(lbl_ver)
        title_top.addStretch()

        lbl_sub = QLabel(
            "Accurate musical key, chord progression & English lyric extractor from YouTube or local music."
        )
        lbl_sub.setProperty("class", "MutedText")
        title_col.addLayout(title_top)
        title_col.addWidget(lbl_sub)

        self.btn_check_updates = QPushButton("Check Updates")
        self.btn_check_updates.clicked.connect(lambda: self.check_for_updates(manual=True))

        header_row.addWidget(lbl_logo)
        header_row.addLayout(title_col, 1)
        header_row.addWidget(self.btn_check_updates, 0, Qt.AlignmentFlag.AlignTop)
        main_layout.addLayout(header_row)

        # Step 1: Language & Accuracy Card
        step1_card = QFrame()
        step1_card.setProperty("class", "Card")
        s1_layout = QVBoxLayout(step1_card)
        s1_layout.setContentsMargins(18, 16, 18, 16)
        s1_layout.setSpacing(12)

        lbl_s1 = QLabel("Step 1 — Select Language & Accuracy")
        lbl_s1.setProperty("class", "SectionTitle")
        s1_layout.addWidget(lbl_s1)

        self.lang_selector = LanguageSelectorWidget()
        self.lang_selector.languageChanged.connect(self._on_language_changed)
        s1_layout.addWidget(self.lang_selector)

        opts_row = QHBoxLayout()
        opts_row.setSpacing(16)

        self.lbl_accuracy = QLabel("English Lyric Accuracy:")
        self.lbl_accuracy.setProperty("class", "MutedText")
        self.combo_accuracy = QComboBox()
        self.combo_accuracy.addItem("Balanced — High Accuracy (medium.en)", AccuracyProfile.BALANCED.value)
        self.combo_accuracy.addItem("Fast — Quick Preview (small.en)", AccuracyProfile.FAST.value)
        self.combo_accuracy.addItem("Maximum — Studio Best (large-v3-turbo)", AccuracyProfile.MAXIMUM.value)

        self.chk_separation = QCheckBox("AI Vocal & Instrumental Separation (recommended for best accuracy)")
        self.chk_separation.setChecked(True)

        opts_row.addWidget(self.lbl_accuracy)
        opts_row.addWidget(self.combo_accuracy)
        opts_row.addSpacing(12)
        opts_row.addWidget(self.chk_separation, 1)
        s1_layout.addLayout(opts_row)
        main_layout.addWidget(step1_card)

        # Step 2: Audio Source Card
        step2_card = QFrame()
        step2_card.setProperty("class", "Card")
        s2_layout = QVBoxLayout(step2_card)
        s2_layout.setContentsMargins(18, 16, 18, 16)
        s2_layout.setSpacing(12)

        lbl_s2 = QLabel("Step 2 — Paste YouTube Link or Upload Music File")
        lbl_s2.setProperty("class", "SectionTitle")
        s2_layout.addWidget(lbl_s2)

        self.source_tabs = QTabWidget()

        # Tab 0: YouTube Link
        yt_tab = QWidget()
        yt_layout = QVBoxLayout(yt_tab)
        yt_layout.setSpacing(8)
        yt_row = QHBoxLayout()
        yt_row.setSpacing(8)
        self.txt_youtube = QLineEdit()
        self.txt_youtube.setPlaceholderText("https://www.youtube.com/watch?v=... or https://youtu.be/...")
        self.txt_youtube.textChanged.connect(self._validate_inputs)
        self.btn_paste = QPushButton("Paste")
        self.btn_paste.clicked.connect(self._paste_youtube_url)
        yt_row.addWidget(self.txt_youtube, 1)
        yt_row.addWidget(self.btn_paste)

        self.lbl_yt_status = QLabel("Paste any public YouTube music video or song URL.")
        self.lbl_yt_status.setProperty("class", "MutedText")
        yt_layout.addLayout(yt_row)
        yt_layout.addWidget(self.lbl_yt_status)

        # Tab 1: Local File Upload
        file_tab = QWidget()
        file_layout = QVBoxLayout(file_tab)
        self.drop_zone = DropZoneWidget()
        self.drop_zone.fileSelected.connect(lambda _: self._validate_inputs())
        file_layout.addWidget(self.drop_zone)

        self.source_tabs.addTab(yt_tab, "YouTube Link")
        self.source_tabs.addTab(file_tab, "Upload Music File")
        self.source_tabs.currentChanged.connect(lambda _: self._validate_inputs())
        s2_layout.addWidget(self.source_tabs)

        # Primary Actions Row
        cta_row = QHBoxLayout()
        cta_row.setSpacing(10)
        self.btn_analyze = QPushButton("Analyze & Extract")
        self.btn_analyze.setObjectName("PrimaryCTA")
        self.btn_analyze.setEnabled(False)
        self.btn_analyze.clicked.connect(self._start_analysis)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("CancelBtn")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self._cancel_analysis)

        cta_row.addWidget(self.btn_analyze, 1)
        cta_row.addWidget(self.btn_cancel)
        s2_layout.addLayout(cta_row)
        main_layout.addWidget(step2_card)

        # Step 3: Live Progress Card
        progress_card = QFrame()
        progress_card.setProperty("class", "Card")
        p_layout = QVBoxLayout(progress_card)
        p_layout.setContentsMargins(18, 16, 18, 16)
        p_layout.setSpacing(10)

        p_header = QHBoxLayout()
        lbl_s3 = QLabel("Analysis Progress")
        lbl_s3.setProperty("class", "SectionTitle")
        self.lbl_elapsed = QLabel("00:00")
        self.lbl_elapsed.setObjectName("VersionBadge")
        p_header.addWidget(lbl_s3)
        p_header.addStretch()
        p_header.addWidget(self.lbl_elapsed)
        p_layout.addLayout(p_header)

        self.stepper = StageStepperWidget()
        p_layout.addWidget(self.stepper)

        overall_row = QHBoxLayout()
        lbl_ov = QLabel("Overall:")
        lbl_ov.setFixedWidth(92)
        self.bar_overall = QProgressBar()
        self.bar_overall.setRange(0, 100)
        self.bar_overall.setValue(0)
        overall_row.addWidget(lbl_ov)
        overall_row.addWidget(self.bar_overall, 1)
        p_layout.addLayout(overall_row)

        stage_row = QHBoxLayout()
        lbl_st = QLabel("Current Stage:")
        lbl_st.setFixedWidth(92)
        self.bar_stage = QProgressBar()
        self.bar_stage.setRange(0, 100)
        self.bar_stage.setValue(0)
        stage_row.addWidget(lbl_st)
        stage_row.addWidget(self.bar_stage, 1)
        p_layout.addLayout(stage_row)

        self.lbl_progress_msg = QLabel("Ready. Choose language and provide a YouTube link or music file.")
        self.lbl_progress_msg.setProperty("class", "MutedText")
        p_layout.addWidget(self.lbl_progress_msg)
        main_layout.addWidget(progress_card)

        # Step 4: Results & Export Card
        results_card = QFrame()
        results_card.setProperty("class", "Card")
        r_layout = QVBoxLayout(results_card)
        r_layout.setContentsMargins(18, 16, 18, 16)
        r_layout.setSpacing(12)

        r_top = QHBoxLayout()
        lbl_s4 = QLabel("Detected Key, Chords & Output")
        lbl_s4.setProperty("class", "SectionTitle")
        r_top.addWidget(lbl_s4)
        r_top.addStretch()

        self.btn_trans_down = QPushButton("-1 Semitone")
        self.btn_trans_reset = QPushButton("Transpose: 0")
        self.btn_trans_up = QPushButton("+1 Semitone")
        self.btn_trans_down.clicked.connect(lambda: self._apply_transpose(-1))
        self.btn_trans_reset.clicked.connect(self._reset_transpose)
        self.btn_trans_up.clicked.connect(lambda: self._apply_transpose(1))
        for b in (self.btn_trans_down, self.btn_trans_reset, self.btn_trans_up):
            b.setEnabled(False)
            r_top.addWidget(b)
        r_layout.addLayout(r_top)

        badges_row = QHBoxLayout()
        badges_row.setSpacing(8)
        self.badge_key = QLabel("Key: —")
        self.badge_key.setProperty("class", "MetricBadge")
        self.badge_bpm = QLabel("Tempo: —")
        self.badge_bpm.setProperty("class", "MetricBadge")
        self.badge_chords = QLabel("Chords: —")
        self.badge_chords.setProperty("class", "MetricBadge")
        badges_row.addWidget(self.badge_key)
        badges_row.addWidget(self.badge_bpm)
        badges_row.addWidget(self.badge_chords, 1)
        r_layout.addLayout(badges_row)

        self.viewer = ChordSheetViewer()
        self.viewer.setMinimumHeight(250)
        r_layout.addWidget(self.viewer, 1)

        export_row = QHBoxLayout()
        export_row.setSpacing(10)
        export_row.addStretch()
        self.btn_copy = QPushButton("Copy to Clipboard")
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._copy_output)

        self.btn_save = QPushButton("Save .txt File")
        self.btn_save.setObjectName("PrimaryCTA")
        self.btn_save.setEnabled(False)
        self.btn_save.clicked.connect(self._save_txt_file)

        export_row.addWidget(self.btn_copy)
        export_row.addWidget(self.btn_save)
        r_layout.addLayout(export_row)
        main_layout.addWidget(results_card, 1)

        # Persistent Footer Bar with Attribution
        footer = QFrame()
        footer.setObjectName("FooterBar")
        f_layout = QHBoxLayout(footer)
        f_layout.setContentsMargins(24, 9, 24, 9)

        self.lbl_footer_left = QLabel(f"{APP_NAME} v{__version__}  •  Open Source (MIT License)")
        self.lbl_footer_left.setProperty("class", "MutedText")

        self.lbl_attribution = QLabel("Built by Jall Fiel")
        self.lbl_attribution.setObjectName("AttributionLabel")

        f_layout.addWidget(self.lbl_footer_left)
        f_layout.addStretch()
        f_layout.addWidget(self.lbl_attribution)
        central_layout.addWidget(footer)

    def _setup_tray(self) -> None:
        self.tray_icon: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        tray = QSystemTrayIcon(self)
        icon_file = resource_path("assets/icon.ico")
        if icon_file.is_file():
            tray.setIcon(QIcon(str(icon_file)))
        elif not self.windowIcon().isNull():
            tray.setIcon(self.windowIcon())
        tray.setToolTip(f"{APP_NAME} v{__version__}")

        menu = QMenu(self)
        act_show = QAction(f"Show {APP_NAME}", self)
        act_show.triggered.connect(self.restore_from_tray)
        act_update = QAction("Check for Updates", self)
        act_update.triggered.connect(lambda: self.check_for_updates(manual=True))
        act_quit = QAction(f"Quit {APP_NAME}", self)
        act_quit.triggered.connect(self.quit_application)

        menu.addAction(act_show)
        menu.addAction(act_update)
        menu.addSeparator()
        menu.addAction(act_quit)

        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.messageClicked.connect(self.restore_from_tray)
        tray.show()
        self.tray_icon = tray

    def _can_minimize_to_tray(self) -> bool:
        return self.tray_icon is not None and self.tray_icon.isVisible()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.restore_from_tray()

    def restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_application(self) -> None:
        if self._worker and self._worker.isRunning():
            reply = QMessageBox.question(
                self,
                f"{APP_NAME} — Processing in Progress",
                "Analysis is still running in the background. Stop processing and quit AltChordify?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return
            self._worker.request_cancel()
            self._worker.wait(5000)

        self._force_quit = True
        if self.tray_icon is not None:
            self.tray_icon.hide()
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def check_for_updates(self, manual: bool = True) -> None:
        if self._update_worker is not None and self._update_worker.isRunning():
            return

        if self._pending_update and self._pending_update.update_available and manual:
            self.open_update_dialog(self._pending_update)
            return

        self._manual_update_check = manual
        if manual:
            self.btn_check_updates.setEnabled(False)
            self.btn_check_updates.setText("Checking...")
            self.lbl_progress_msg.setText("Checking GitHub Releases for updates...")

        self._update_worker = UpdateCheckWorker(__version__, self)
        self._update_worker.result_ready.connect(self._on_update_check_done)
        self._update_worker.check_failed.connect(self._on_update_check_failed)
        self._update_worker.start()

    def _on_update_check_done(self, info: UpdateInfo) -> None:
        self.btn_check_updates.setEnabled(True)
        if info.update_available:
            self._pending_update = info
            self.btn_check_updates.setObjectName("UpdateHighlightBtn")
            self.btn_check_updates.setText(f"Update Ready (v{info.latest_version})")
            self.btn_check_updates.style().unpolish(self.btn_check_updates)
            self.btn_check_updates.style().polish(self.btn_check_updates)
            self.lbl_progress_msg.setText(f"New release available: v{info.latest_version}")
            self.open_update_dialog(info)
        else:
            self._pending_update = None
            self.btn_check_updates.setText("Check Updates")
            if self._manual_update_check:
                self.lbl_progress_msg.setText(f"You are on the latest version (v{__version__}).")
                QMessageBox.information(
                    self,
                    f"{APP_NAME} — Up to Date",
                    f"AltChordify v{__version__} is already the latest version.",
                )

    def _on_update_check_failed(self, err: str) -> None:
        self.btn_check_updates.setEnabled(True)
        self.btn_check_updates.setText("Check Updates")
        if self._manual_update_check:
            self.lbl_progress_msg.setText("Update check failed.")
            QMessageBox.warning(
                self,
                f"{APP_NAME} — Update Check Failed",
                f"Could not check for updates right now:\n{err}",
            )

    def open_update_dialog(self, info: UpdateInfo) -> None:
        dlg = UpdateDialog(info, self)
        dlg.install_started.connect(self._on_update_install_started)
        dlg.exec()

    def _on_update_install_started(self) -> None:
        self._force_quit = True
        if self._worker and self._worker.isRunning():
            self._worker.request_cancel()
            self._worker.wait(3000)
        if self.tray_icon is not None:
            self.tray_icon.hide()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _on_language_changed(self, language: str) -> None:
        is_english = language == LanguageMode.ENGLISH.value
        self.lbl_accuracy.setVisible(is_english)
        self.combo_accuracy.setVisible(is_english)
        self.stepper.set_language_mode(language)

    def _paste_youtube_url(self) -> None:
        text = QApplication.clipboard().text().strip()
        if text:
            self.txt_youtube.setText(text)
            self.source_tabs.setCurrentIndex(0)

    def _validate_inputs(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self.btn_analyze.setEnabled(False)
            return

        if self.source_tabs.currentIndex() == 0:
            url = self.txt_youtube.text().strip()
            valid = is_youtube_url(url)
            if not url:
                self.lbl_yt_status.setText("Paste any public YouTube music video or song URL.")
                self.lbl_yt_status.setStyleSheet("color: #8BB8A6;")
            elif valid:
                self.lbl_yt_status.setText("Valid YouTube link ready.")
                self.lbl_yt_status.setStyleSheet("color: #6EE7B7;")
            else:
                self.lbl_yt_status.setText("Please enter a valid youtube.com or youtu.be URL.")
                self.lbl_yt_status.setStyleSheet("color: #FCA5A5;")
            self.btn_analyze.setEnabled(valid)
        else:
            has_file = bool(self.drop_zone.selected_path and Path(self.drop_zone.selected_path).is_file())
            self.btn_analyze.setEnabled(has_file)

    def _set_running_state(self, running: bool) -> None:
        self.lang_selector.setEnabled(not running)
        self.combo_accuracy.setEnabled(not running)
        self.chk_separation.setEnabled(not running)
        self.source_tabs.setEnabled(not running)
        self.btn_analyze.setEnabled(not running)
        self.btn_cancel.setEnabled(running)
        if running:
            self._elapsed_seconds = 0
            self.lbl_elapsed.setText("00:00")
            self._timer.start()
        else:
            self._timer.stop()
            self._validate_inputs()

    def _on_tick_timer(self) -> None:
        self._elapsed_seconds += 1
        mins = self._elapsed_seconds // 60
        secs = self._elapsed_seconds % 60
        self.lbl_elapsed.setText(f"{mins:02d}:{secs:02d}")

    def _start_analysis(self) -> None:
        is_yt = self.source_tabs.currentIndex() == 0
        source = self.txt_youtube.text().strip() if is_yt else self.drop_zone.selected_path
        if not source:
            return

        config = AnalysisConfig(
            source=source,
            is_youtube=is_yt,
            language=self.lang_selector.selected_language(),
            accuracy_profile=self.combo_accuracy.currentData() or AccuracyProfile.BALANCED.value,
            use_vocal_separation=self.chk_separation.isChecked(),
        )

        self.stepper.reset()
        self.bar_overall.setValue(0)
        self.bar_stage.setValue(0)
        self.lbl_progress_msg.setText("Starting analysis...")
        self._set_running_state(True)

        self._worker = AnalysisWorker(config, self)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_result.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.cancelled.connect(self._on_cancelled)
        self._worker.start()

    def _cancel_analysis(self) -> None:
        if self._worker and self._worker.isRunning():
            self.lbl_progress_msg.setText("Cancelling...")
            self.btn_cancel.setEnabled(False)
            self._worker.request_cancel()

    def _on_progress(self, upd: ProgressUpdate) -> None:
        self.stepper.set_active_stage(upd.stage_index)
        self.bar_overall.setValue(int(round(upd.overall_percent)))
        self.bar_stage.setValue(int(round(upd.stage_percent)))
        self.lbl_progress_msg.setText(upd.message)

    def _on_finished(self, result: AnalysisResult) -> None:
        self._set_running_state(False)
        self.stepper.mark_all_done()
        self.bar_overall.setValue(100)
        self.bar_stage.setValue(100)
        self.lbl_progress_msg.setText(f"Complete! Key: {result.key} ({result.separation_used})")
        self.display_result(result)
        if not self.isVisible() and self.tray_icon is not None:
            self.tray_icon.showMessage(
                f"{APP_NAME} — Analysis Complete",
                f"{result.title} ({result.key}) is ready! Click here to view.",
                QSystemTrayIcon.MessageIcon.Information,
                5000,
            )

    def _on_failed(self, err: str) -> None:
        self._set_running_state(False)
        self.lbl_progress_msg.setText(f"Error: {err}")
        if not self.isVisible() and self.tray_icon is not None:
            self.tray_icon.showMessage(
                f"{APP_NAME} — Analysis Error",
                err,
                QSystemTrayIcon.MessageIcon.Critical,
                5000,
            )
        else:
            QMessageBox.critical(self, f"{APP_NAME} — Analysis Error", err)

    def _on_cancelled(self) -> None:
        self._set_running_state(False)
        self.stepper.reset()
        self.bar_overall.setValue(0)
        self.bar_stage.setValue(0)
        self.lbl_progress_msg.setText("Analysis cancelled.")

    def display_result(self, result: AnalysisResult) -> None:
        self._result = result
        self._transpose_steps = 0
        self._refresh_transposed_view()
        for w in (self.btn_trans_down, self.btn_trans_reset, self.btn_trans_up, self.btn_copy, self.btn_save):
            w.setEnabled(True)

    def _apply_transpose(self, delta: int) -> None:
        if self._result is None:
            return
        self._transpose_steps = ((self._transpose_steps + delta + 6) % 12) - 6
        self._refresh_transposed_view()

    def _reset_transpose(self) -> None:
        if self._result is None:
            return
        self._transpose_steps = 0
        self._refresh_transposed_view()

    def _refresh_transposed_view(self) -> None:
        if self._result is None:
            return
        key_str, unique_chords, text = format_transposed_result(self._result, self._transpose_steps)
        sign = "+" if self._transpose_steps > 0 else ""
        self.btn_trans_reset.setText(f"Transpose: {sign}{self._transpose_steps}")
        self.badge_key.setText(f"Key: {key_str}")
        self.badge_bpm.setText(f"Tempo: {round(self._result.tempo_bpm)} BPM")
        self.badge_chords.setText(f"Chords: {', '.join(unique_chords) if unique_chords else 'None'}")
        self.viewer.set_chord_sheet(text)

    def _copy_output(self) -> None:
        text = self.viewer.raw_text()
        if text:
            QApplication.clipboard().setText(text)
            self.lbl_progress_msg.setText("Chord sheet copied to clipboard.")

    def _save_txt_file(self) -> None:
        if self._result is None:
            return
        default_name = f"{_sanitize_filename(self._result.title)} - AltChordify.txt"
        save_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Chord Sheet",
            default_name,
            "Text Files (*.txt);;All Files (*.*)",
        )
        if save_path:
            Path(save_path).write_text(self.viewer.raw_text(), encoding="utf-8")
            self.lbl_progress_msg.setText(f"Saved: {save_path}")

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._force_quit and self._can_minimize_to_tray():
            event.ignore()
            self.hide()
            if self.tray_icon is not None:
                if self._worker and self._worker.isRunning():
                    self.tray_icon.showMessage(
                        f"{APP_NAME} — Still Processing",
                        "Your song is still being analyzed in the background. Click the tray icon to reopen.",
                        QSystemTrayIcon.MessageIcon.Information,
                        4000,
                    )
                elif not self._notified_tray_once:
                    self._notified_tray_once = True
                    self.tray_icon.showMessage(
                        f"{APP_NAME} — Minimized to Tray",
                        "AltChordify stays in the system tray to prevent accidental closure. Right-click the tray icon to quit.",
                        QSystemTrayIcon.MessageIcon.Information,
                        3500,
                    )
            return

        if self._worker and self._worker.isRunning():
            self._worker.request_cancel()
            self._worker.wait(5000)
        if self.tray_icon is not None:
            self.tray_icon.hide()
        event.accept()
