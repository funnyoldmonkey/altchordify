"""In-app GitHub Releases update check worker and download/install dialog."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from altchordify import APP_NAME, __version__
from altchordify.updater import (
    UpdateInfo,
    check_for_updates,
    download_update_asset,
    is_frozen_portable,
    launch_in_app_update,
)


class UpdateCheckWorker(QThread):
    result_ready = Signal(object)  # UpdateInfo
    check_failed = Signal(str)

    def __init__(self, current_version: str = __version__, parent=None) -> None:
        super().__init__(parent)
        self.current_version = current_version

    def run(self) -> None:
        try:
            info = check_for_updates(self.current_version)
            self.result_ready.emit(info)
        except Exception as exc:
            self.check_failed.emit(str(exc))


class UpdateDownloadWorker(QThread):
    progress = Signal(float, str)
    downloaded = Signal(object)  # Path
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, url: str, filename: str, parent=None) -> None:
        super().__init__(parent)
        self.url = url
        self.filename = filename
        self.cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            path = download_update_asset(
                self.url,
                self.filename,
                progress_cb=lambda p, m: self.progress.emit(p, m),
                cancel_event=self.cancel_event,
            )
            if self.cancel_event.is_set():
                self.cancelled.emit()
            else:
                self.downloaded.emit(path)
        except InterruptedError:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateDialog(QDialog):
    """Shades-of-green dialog that downloads and installs an update directly in-app."""

    install_started = Signal()

    def __init__(self, info: UpdateInfo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.info = info
        self._dl_worker: UpdateDownloadWorker | None = None
        self._use_portable = bool(is_frozen_portable() and info.portable_url)

        self.setWindowTitle(f"{APP_NAME} — Update Available")
        self.setModal(True)
        self.resize(520, 380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        lbl_head = QLabel(f"New Update Available: v{info.latest_version}")
        lbl_head.setStyleSheet("color: #6EE7B7; font-size: 18px; font-weight: 800;")
        layout.addWidget(lbl_head)

        lbl_ver = QLabel(
            f"Current version: v{info.current_version}   ->   Latest release tag: {info.tag_name}"
        )
        lbl_ver.setProperty("class", "MutedText")
        layout.addWidget(lbl_ver)

        self.txt_notes = QTextEdit()
        self.txt_notes.setReadOnly(True)
        self.txt_notes.setPlainText(info.release_notes)
        self.txt_notes.setStyleSheet(
            "background-color: #061510; color: #ECFDF5; border: 1px solid #235342;"
            "border-radius: 10px; padding: 10px;"
        )
        layout.addWidget(self.txt_notes, 1)

        self.lbl_status = QLabel("Ready to download and install automatically in-app.")
        self.lbl_status.setProperty("class", "MutedText")
        layout.addWidget(self.lbl_status)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setVisible(False)
        layout.addWidget(self.bar)

        btn_row = QHBoxLayout()
        btn_row.addStretch()

        self.btn_later = QPushButton("Later")
        self.btn_later.clicked.connect(self._on_later_or_cancel)

        self.btn_install = QPushButton("Download & Install Update")
        self.btn_install.setObjectName("PrimaryCTA")
        self.btn_install.clicked.connect(self._start_download)

        has_asset = bool(self._target_asset()[0])
        if not has_asset:
            self.btn_install.setEnabled(False)
            self.lbl_status.setText("No downloadable Windows installer asset was attached to this release.")

        btn_row.addWidget(self.btn_later)
        btn_row.addWidget(self.btn_install)
        layout.addLayout(btn_row)

    def _target_asset(self) -> tuple[str | None, str | None, bool]:
        if self._use_portable and self.info.portable_url and self.info.portable_name:
            return self.info.portable_url, self.info.portable_name, True
        if self.info.installer_url and self.info.installer_name:
            return self.info.installer_url, self.info.installer_name, False
        if self.info.portable_url and self.info.portable_name:
            return self.info.portable_url, self.info.portable_name, True
        return None, None, False

    def _start_download(self) -> None:
        url, filename, is_zip = self._target_asset()
        if not url or not filename:
            return

        self.btn_install.setEnabled(False)
        self.btn_later.setText("Cancel Download")
        self.bar.setVisible(True)
        self.bar.setValue(0)
        self.lbl_status.setText(f"Downloading {filename}...")

        self._dl_worker = UpdateDownloadWorker(url, filename, self)
        self._dl_worker.progress.connect(self._on_dl_progress)
        self._dl_worker.downloaded.connect(lambda p: self._on_dl_finished(p, is_zip))
        self._dl_worker.failed.connect(self._on_dl_failed)
        self._dl_worker.cancelled.connect(self._on_dl_cancelled)
        self._dl_worker.start()

    def _on_later_or_cancel(self) -> None:
        if self._dl_worker and self._dl_worker.isRunning():
            self.btn_later.setEnabled(False)
            self.lbl_status.setText("Cancelling download...")
            self._dl_worker.request_cancel()
        else:
            self.reject()

    def _on_dl_progress(self, pct: float, msg: str) -> None:
        self.bar.setValue(int(round(pct)))
        self.lbl_status.setText(msg)

    def _on_dl_finished(self, path: Path, is_zip: bool) -> None:
        self.bar.setValue(100)
        self.lbl_status.setText("Installing update and restarting AltChordify...")
        try:
            launch_in_app_update(path, is_portable_zip=is_zip)
            self.accept()
            self.install_started.emit()
        except Exception as exc:
            QMessageBox.critical(self, f"{APP_NAME} — Update Error", f"Failed to launch updater: {exc}")
            self.btn_install.setEnabled(True)
            self.btn_later.setText("Later")
            self.btn_later.setEnabled(True)

    def _on_dl_failed(self, err: str) -> None:
        self.lbl_status.setText(f"Download failed: {err}")
        self.btn_install.setEnabled(True)
        self.btn_later.setText("Later")
        self.btn_later.setEnabled(True)
        QMessageBox.warning(self, f"{APP_NAME} — Update Download Failed", err)

    def _on_dl_cancelled(self) -> None:
        self.bar.setVisible(False)
        self.lbl_status.setText("Update download cancelled.")
        self.btn_install.setEnabled(True)
        self.btn_later.setText("Later")
        self.btn_later.setEnabled(True)
