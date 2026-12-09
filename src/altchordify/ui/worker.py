"""Background QThread worker running the AltChordify analysis pipeline."""

from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal

from altchordify.audio.loader import CancelledError
from altchordify.models import AnalysisConfig, AnalysisResult, ProgressUpdate
from altchordify.pipeline import run_analysis


class AnalysisWorker(QThread):
    progress = Signal(object)         # ProgressUpdate
    finished_result = Signal(object)  # AnalysisResult
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, config: AnalysisConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self.cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            result = run_analysis(
                self.config,
                progress_cb=lambda upd: self.progress.emit(upd),
                cancel_event=self.cancel_event,
            )
            if self.cancel_event.is_set():
                self.cancelled.emit()
            else:
                self.finished_result.emit(result)
        except CancelledError:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))
