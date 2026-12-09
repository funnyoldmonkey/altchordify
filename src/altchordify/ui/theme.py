"""Shades-of-green QSS theme and palette constants for AltChordify."""

PALETTE = {
    "bg_canvas": "#081C15",
    "bg_card": "#0F2920",
    "bg_elevated": "#16382C",
    "bg_input": "#0B221A",
    "border": "#235342",
    "border_focus": "#34D399",
    "primary": "#10B981",
    "primary_hover": "#34D399",
    "primary_pressed": "#059669",
    "mint_highlight": "#6EE7B7",
    "text_primary": "#ECFDF5",
    "text_secondary": "#8BB8A6",
    "text_muted": "#5E8B79",
    "danger": "#EF4444",
    "danger_bg": "#3A1518",
}

GREEN_THEME_QSS = """
QMainWindow, QWidget#CentralRoot, QDialog {
    background-color: #081C15;
    color: #ECFDF5;
    font-family: "Segoe UI", "Inter", sans-serif;
    font-size: 13px;
}

QFrame#FooterBar {
    background-color: #0A2119;
    border-top: 1px solid #235342;
}

QLabel#AttributionLabel {
    color: #6EE7B7;
    font-size: 12px;
    font-weight: 700;
}

QPushButton#UpdateHighlightBtn {
    background-color: #134E3A;
    color: #6EE7B7;
    border: 1px solid #34D399;
    border-radius: 9px;
    padding: 7px 14px;
    font-weight: 700;
}

QPushButton#UpdateHighlightBtn:hover {
    background-color: #10B981;
    color: #041912;
}

QScrollArea {
    background-color: transparent;
    border: none;
}

QWidget#ScrollContainer {
    background-color: #081C15;
}

QFrame.Card {
    background-color: #0F2920;
    border: 1px solid #235342;
    border-radius: 14px;
}

QLabel.SectionTitle {
    color: #6EE7B7;
    font-size: 13px;
    font-weight: 700;
    letter-spacing: 0.5px;
    text-transform: uppercase;
}

QLabel.MutedText {
    color: #8BB8A6;
    font-size: 12px;
}

QLabel#AppTitle {
    color: #ECFDF5;
    font-size: 22px;
    font-weight: 800;
    letter-spacing: 0.3px;
}

QLabel#VersionBadge {
    background-color: #16382C;
    color: #6EE7B7;
    border: 1px solid #2A634E;
    border-radius: 10px;
    padding: 2px 10px;
    font-size: 11px;
    font-weight: 700;
}

QLabel.MetricBadge {
    background-color: #16382C;
    color: #ECFDF5;
    border: 1px solid #2A634E;
    border-radius: 9px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 600;
}

QPushButton {
    background-color: #16382C;
    color: #ECFDF5;
    border: 1px solid #2A634E;
    border-radius: 9px;
    padding: 8px 16px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #1D493A;
    border-color: #34D399;
}

QPushButton:pressed {
    background-color: #0E2B21;
}

QPushButton:disabled {
    background-color: #0C2119;
    color: #4D7465;
    border-color: #193B2F;
}

QPushButton#PrimaryCTA {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #059669, stop:1 #10B981);
    color: #041912;
    border: none;
    border-radius: 11px;
    padding: 12px 24px;
    font-size: 14px;
    font-weight: 800;
}

QPushButton#PrimaryCTA:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #10B981, stop:1 #34D399);
}

QPushButton#PrimaryCTA:pressed {
    background-color: #047857;
}

QPushButton#PrimaryCTA:disabled {
    background-color: #16382C;
    color: #537A6B;
}

QPushButton#CancelBtn {
    background-color: #2A1618;
    color: #FCA5A5;
    border: 1px solid #6E2B30;
    border-radius: 11px;
    padding: 12px 18px;
    font-weight: 700;
}

QPushButton#CancelBtn:hover {
    background-color: #3D1D20;
    border-color: #EF4444;
}

QPushButton.LangCard {
    background-color: #0B221A;
    border: 2px solid #235342;
    border-radius: 12px;
    padding: 14px 16px;
    text-align: left;
    color: #CBEBE0;
}

QPushButton.LangCard:hover {
    border-color: #34D399;
    background-color: #123126;
}

QPushButton.LangCard:checked {
    background-color: #133C2D;
    border: 2px solid #10B981;
    color: #ECFDF5;
}

QLineEdit {
    background-color: #0B221A;
    color: #ECFDF5;
    border: 1px solid #235342;
    border-radius: 9px;
    padding: 9px 12px;
    selection-background-color: #10B981;
    selection-color: #041912;
}

QLineEdit:focus {
    border: 1px solid #34D399;
}

QComboBox {
    background-color: #0B221A;
    color: #ECFDF5;
    border: 1px solid #235342;
    border-radius: 9px;
    padding: 7px 12px;
    min-width: 190px;
}

QComboBox:hover, QComboBox:focus {
    border-color: #34D399;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #0F2920;
    color: #ECFDF5;
    border: 1px solid #2A634E;
    selection-background-color: #10B981;
    selection-color: #041912;
}

QCheckBox {
    color: #CBEBE0;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 5px;
    border: 1px solid #2E6B55;
    background-color: #0B221A;
}

QCheckBox::indicator:checked {
    background-color: #10B981;
    border-color: #34D399;
}

QTabWidget::pane {
    border: 1px solid #235342;
    border-radius: 11px;
    background-color: #0B221A;
    padding: 12px;
    top: -1px;
}

QTabBar::tab {
    background-color: #0B221A;
    color: #8BB8A6;
    border: 1px solid #235342;
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 8px 18px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #16382C;
    color: #6EE7B7;
    border-color: #10B981;
}

QProgressBar {
    background-color: #071611;
    border: 1px solid #235342;
    border-radius: 8px;
    text-align: center;
    color: #ECFDF5;
    font-weight: 700;
    min-height: 20px;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #059669, stop:0.6 #10B981, stop:1 #6EE7B7);
    border-radius: 7px;
}

QFrame#DropZone {
    background-color: #091E17;
    border: 2px dashed #2A634E;
    border-radius: 12px;
}

QFrame#DropZone[dragActive="true"] {
    background-color: #12382A;
    border: 2px dashed #34D399;
}

QTextEdit#ChordSheetViewer {
    background-color: #061510;
    color: #ECFDF5;
    border: 1px solid #235342;
    border-radius: 11px;
    padding: 12px;
    font-family: "Cascadia Mono", "Consolas", "Courier New", monospace;
    font-size: 13px;
}

QScrollBar:vertical {
    background: #081C15;
    width: 10px;
    border-radius: 5px;
}

QScrollBar::handle:vertical {
    background: #235342;
    border-radius: 5px;
    min-height: 24px;
}

QScrollBar::handle:vertical:hover {
    background: #10B981;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
