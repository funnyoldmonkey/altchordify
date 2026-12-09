"""Custom shades-of-green widgets for AltChordify."""

from __future__ import annotations

import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from altchordify.audio.loader import SUPPORTED_EXTENSIONS
from altchordify.models import LanguageMode

_CHORD_LINE_RE = re.compile(
    r"^(?:[A-G](?:#|b)?(?:maj7|m7|sus4|sus2|dim|aug|m|7)?|N)(?:\s+(?:[A-G](?:#|b)?(?:maj7|m7|sus4|sus2|dim|aug|m|7)?|N))*$"
)
_TIMESTAMP_CHORD_RE = re.compile(r"^\[\d{2}:\d{2}\]\s+")


class LanguageSelectorWidget(QWidget):
    """Step 1 language cards: English (Key + Chords + Lyrics) vs Other (Key + Chords Only)."""

    languageChanged = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        self.group = QButtonGroup(self)
        self.group.setExclusive(True)

        self.btn_english = QPushButton(
            "English\nDetects Key, Chords & Synced Lyrics"
        )
        self.btn_english.setCheckable(True)
        self.btn_english.setChecked(True)
        self.btn_english.setProperty("class", "LangCard")
        self.btn_english.setMinimumHeight(62)

        self.btn_other = QPushButton(
            "Other Language\nDetects Key & Chords Only"
        )
        self.btn_other.setCheckable(True)
        self.btn_other.setProperty("class", "LangCard")
        self.btn_other.setMinimumHeight(62)

        self.group.addButton(self.btn_english, 0)
        self.group.addButton(self.btn_other, 1)

        layout.addWidget(self.btn_english, 1)
        layout.addWidget(self.btn_other, 1)

        self.btn_english.toggled.connect(self._on_toggled)
        self.btn_other.toggled.connect(self._on_toggled)

    def _on_toggled(self) -> None:
        self.languageChanged.emit(self.selected_language())

    def selected_language(self) -> str:
        if self.btn_other.isChecked():
            return LanguageMode.OTHER.value
        return LanguageMode.ENGLISH.value

    def set_language(self, language: str) -> None:
        if language == LanguageMode.OTHER.value:
            self.btn_other.setChecked(True)
        else:
            self.btn_english.setChecked(True)


class DropZoneWidget(QFrame):
    """Drag-and-drop music file zone + native file chooser."""

    fileSelected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(112)
        self._selected_path: str = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_status = QLabel("Drag & drop a music file here (MP3, WAV, FLAC, M4A, OGG, MP4)")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_status.setWordWrap(True)

        self.btn_browse = QPushButton("Browse Music File...")
        self.btn_browse.setMaximumWidth(200)
        self.btn_browse.clicked.connect(self._browse_file)

        layout.addWidget(self.lbl_status)
        layout.addWidget(self.btn_browse, 0, Qt.AlignmentFlag.AlignCenter)

    @property
    def selected_path(self) -> str:
        return self._selected_path

    def set_file(self, path_str: str) -> None:
        p = Path(path_str)
        if not p.is_file():
            return
        self._selected_path = str(p)
        size_mb = p.stat().st_size / (1024 * 1024)
        self.lbl_status.setText(f"Selected: {p.name} ({size_mb:.2f} MB)")
        self.fileSelected.emit(self._selected_path)

    def _browse_file(self) -> None:
        exts = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Music File",
            "",
            f"Audio/Video Files ({exts});;All Files (*.*)",
        )
        if file_path:
            self.set_file(file_path)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            p = Path(urls[0].toLocalFile())
            if p.suffix.lower() in SUPPORTED_EXTENSIONS:
                self.setProperty("dragActive", "true")
                self.style().unpolish(self)
                self.style().polish(self)
                event.acceptProposedAction()
                return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.setProperty("dragActive", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        self.setProperty("dragActive", "false")
        self.style().unpolish(self)
        self.style().polish(self)
        urls = event.mimeData().urls()
        if urls and urls[0].isLocalFile():
            p = Path(urls[0].toLocalFile())
            if p.suffix.lower() in SUPPORTED_EXTENSIONS:
                self.set_file(str(p))
                event.acceptProposedAction()
                return
        event.ignore()


class StageStepperWidget(QWidget):
    """Horizontal pill indicators showing live pipeline stage progress."""

    ENGLISH_STAGES = ["1. Audio", "2. Separation", "3. Key & Tempo", "4. Chords", "5. Lyrics", "6. Format"]
    OTHER_STAGES = ["1. Audio", "2. Separation", "3. Key & Tempo", "4. Chords", "5. Format"]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._pills: list[QLabel] = []
        self._is_english = True
        self.set_language_mode(LanguageMode.ENGLISH.value)

    def set_language_mode(self, language: str) -> None:
        self._is_english = language == LanguageMode.ENGLISH.value
        names = self.ENGLISH_STAGES if self._is_english else self.OTHER_STAGES
        while self._layout.count():
            item = self._layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._pills.clear()

        for name in names:
            lbl = QLabel(name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._layout.addWidget(lbl, 1)
            self._pills.append(lbl)
        self.reset()

    def reset(self) -> None:
        for i in range(len(self._pills)):
            self._style_pill(i, "pending")

    def set_active_stage(self, active_idx: int) -> None:
        for i in range(len(self._pills)):
            if i < active_idx:
                self._style_pill(i, "done")
            elif i == active_idx:
                self._style_pill(i, "active")
            else:
                self._style_pill(i, "pending")

    def mark_all_done(self) -> None:
        for i in range(len(self._pills)):
            self._style_pill(i, "done")

    def _style_pill(self, idx: int, state: str) -> None:
        lbl = self._pills[idx]
        if state == "done":
            lbl.setStyleSheet(
                "background-color: #0D3B2C; color: #6EE7B7; border: 1px solid #10B981;"
                "border-radius: 8px; padding: 5px 6px; font-size: 11px; font-weight: 700;"
            )
        elif state == "active":
            lbl.setStyleSheet(
                "background-color: #10B981; color: #041912; border: 1px solid #6EE7B7;"
                "border-radius: 8px; padding: 5px 6px; font-size: 11px; font-weight: 800;"
            )
        else:
            lbl.setStyleSheet(
                "background-color: #0B221A; color: #6D9A89; border: 1px solid #1D4435;"
                "border-radius: 8px; padding: 5px 6px; font-size: 11px; font-weight: 600;"
            )


class ChordSheetViewer(QTextEdit):
    """Monospace chord sheet viewer with mint-green chord highlighting and exact plain text export."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ChordSheetViewer")
        self.setReadOnly(True)
        self.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        font = QFont("Consolas", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self._raw_text = ""

    def set_chord_sheet(self, text: str) -> None:
        self._raw_text = text
        self.clear()
        cursor = self.textCursor()

        fmt_header = QTextCharFormat()
        fmt_header.setForeground(QColor("#8BB8A6"))

        fmt_section = QTextCharFormat()
        fmt_section.setForeground(QColor("#34D399"))
        fmt_section.setFontWeight(QFont.Weight.Bold)

        fmt_chord = QTextCharFormat()
        fmt_chord.setForeground(QColor("#6EE7B7"))
        fmt_chord.setFontWeight(QFont.Weight.Bold)

        fmt_lyric = QTextCharFormat()
        fmt_lyric.setForeground(QColor("#ECFDF5"))

        lines = text.splitlines()
        in_header = True
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if in_header:
                cursor.insertText(line, fmt_header)
                if stripped.startswith("="):
                    in_header = False
            elif stripped.startswith("[") and stripped.endswith("]"):
                cursor.insertText(line, fmt_section)
            elif _TIMESTAMP_CHORD_RE.match(stripped) or (stripped and _CHORD_LINE_RE.match(stripped)):
                cursor.insertText(line, fmt_chord)
            else:
                cursor.insertText(line, fmt_lyric)

            if idx < len(lines) - 1:
                cursor.insertText("\n")

        self.setTextCursor(QTextCursor(self.document()))

    def raw_text(self) -> str:
        return self._raw_text
