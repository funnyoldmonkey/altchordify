"""Shades-of-green startup splash screen (3-5 seconds) with app details & attribution."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from altchordify import APP_NAME, __version__
from altchordify.paths import resource_path


class SplashScreen(QWidget):
    """Frameless emerald splash screen displayed for ~3.8 seconds on launch."""

    finished = Signal()

    def __init__(self, duration_ms: int = 3800, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._duration_ms = max(100, duration_ms)
        self._elapsed_ms = 0
        self._step_ms = 40
        self._finished_emitted = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.SplashScreen
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(560, 380)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QFrame()
        card.setStyleSheet(
            """
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #061A13, stop:0.55 #0C2A1F, stop:1 #113C2C);
                border: 2px solid #10B981;
                border-radius: 18px;
            }
            QLabel {
                background: transparent;
                border: none;
            }
            """
        )
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(28, 26, 28, 22)
        layout.setSpacing(10)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Logo
        lbl_logo = QLabel()
        lbl_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_file = resource_path("assets/logo.png")
        if logo_file.is_file():
            pix = QPixmap(str(logo_file)).scaled(
                92, 92, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            lbl_logo.setPixmap(pix)
        layout.addWidget(lbl_logo)

        # Title + version
        title_row = QHBoxLayout()
        title_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.setSpacing(10)
        lbl_title = QLabel(APP_NAME)
        lbl_title.setStyleSheet("color: #ECFDF5; font-size: 26px; font-weight: 800;")
        lbl_ver = QLabel(f"v{__version__}")
        lbl_ver.setStyleSheet(
            "background-color: #16382C; color: #6EE7B7; border: 1px solid #2E6B55;"
            "border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 700;"
        )
        title_row.addWidget(lbl_title)
        title_row.addWidget(lbl_ver)
        layout.addLayout(title_row)

        # App details
        lbl_desc = QLabel(
            "AI Musical Key, Chord Progression & English Lyric Sheet Extractor"
        )
        lbl_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_desc.setStyleSheet("color: #A7F3D0; font-size: 13px; font-weight: 600;")
        layout.addWidget(lbl_desc)

        # Feature pills
        pills_row = QHBoxLayout()
        pills_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pills_row.setSpacing(8)
        for pill_text in ("YouTube & Local Audio", "MDX-Net Stem Separation", "[Chords] / [Lyrics] Export"):
            pill = QLabel(pill_text)
            pill.setStyleSheet(
                "background-color: #092018; color: #8BB8A6; border: 1px solid #235342;"
                "border-radius: 8px; padding: 4px 9px; font-size: 11px; font-weight: 600;"
            )
            pills_row.addWidget(pill)
        layout.addLayout(pills_row)

        layout.addSpacing(8)

        # Status & loading bar
        self.lbl_status = QLabel("Initializing audio & DSP engines...")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_status.setStyleSheet("color: #8BB8A6; font-size: 12px;")
        layout.addWidget(self.lbl_status)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFixedHeight(20)
        self.progress_bar.setStyleSheet(
            """
            QProgressBar {
                background-color: #061510;
                border: 1px solid #235342;
                border-radius: 8px;
                color: #ECFDF5;
                font-size: 11px;
                font-weight: 700;
                text-align: center;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #059669, stop:0.6 #10B981, stop:1 #6EE7B7);
                border-radius: 7px;
            }
            """
        )
        layout.addWidget(self.progress_bar)

        layout.addSpacing(4)

        # Attribution
        self.lbl_attribution = QLabel("Built by Jall Fiel  •  Open Source (MIT License)")
        self.lbl_attribution.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_attribution.setStyleSheet("color: #6EE7B7; font-size: 12px; font-weight: 700;")
        layout.addWidget(self.lbl_attribution)

        self._timer = QTimer(self)
        self._timer.setInterval(self._step_ms)
        self._timer.timeout.connect(self._on_tick)

    def start(self) -> None:
        self._elapsed_ms = 0
        self._finished_emitted = False
        self.progress_bar.setValue(0)
        self.show()
        self._center_on_screen()
        self._timer.start()

    def _center_on_screen(self) -> None:
        screen = self.screen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(
                geo.center().x() - self.width() // 2,
                geo.center().y() - self.height() // 2,
            )

    def _on_tick(self) -> None:
        self._elapsed_ms += self._step_ms
        pct = min(100, int(round(100.0 * self._elapsed_ms / self._duration_ms)))
        self.progress_bar.setValue(pct)

        if pct < 30:
            self.lbl_status.setText("Loading harmonic & chord recognition models...")
        elif pct < 65:
            self.lbl_status.setText("Preparing stem separation & Whisper STT runtime...")
        elif pct < 95:
            self.lbl_status.setText("Starting AltChordify workspace...")
        else:
            self.lbl_status.setText("Ready!")

        if self._elapsed_ms >= self._duration_ms and not self._finished_emitted:
            self._finished_emitted = True
            self._timer.stop()
            self.finished.emit()
