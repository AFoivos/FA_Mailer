from __future__ import annotations

import sys
from pathlib import Path


def resource_path(relative_path: str) -> str:
    base_path = getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)
    return str(Path(base_path) / relative_path)


# Palette: neutral greys, one accent (blue), one danger (red).
ACCENT = "#1f5fbf"
ACCENT_HOVER = "#1a52a6"
ACCENT_PRESSED = "#164588"
ACCENT_SOFT = "#e7effb"
BORDER = "#dde2ea"
BG = "#f3f5f8"
TEXT = "#1c2533"
MUTED = "#5d6a7e"

CHECK_ICON = resource_path("assets/check.svg").replace("\\", "/")

APP_STYLE = f"""
QMainWindow, QWidget#centralwidget {{
    background: {BG};
}}

QWidget {{
    color: {TEXT};
    font-family: "Segoe UI", "Noto Sans", sans-serif;
    font-size: 13px;
}}

/* ---------- top bar ---------- */
QFrame#TopBar {{
    background: #ffffff;
    border-bottom: 1px solid {BORDER};
}}
QLabel#AppTitle {{
    font-size: 17px;
    font-weight: 700;
    color: {ACCENT};
}}
QLabel#AppSubtitle {{
    font-size: 12px;
    color: {MUTED};
}}
QFrame#Chip {{
    background: {BG};
    border: 1px solid {BORDER};
    border-radius: 6px;
}}
QLabel#ChipLabel {{
    font-size: 11px;
    color: {MUTED};
}}
QLabel#ChipValue {{
    font-size: 13px;
    font-weight: 600;
}}

/* ---------- cards ---------- */
QFrame#Card {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QScrollArea#SetupScroll, QWidget#SetupContent {{
    background: transparent;
}}
QWidget#providerStack, QWidget#providerStack > QWidget {{
    background: transparent;
}}
QLabel#CardTitle {{
    font-size: 14px;
    font-weight: 700;
    padding-bottom: 4px;
}}
QLabel#FieldLabel {{
    font-size: 12px;
    font-weight: 600;
    color: {MUTED};
    padding-top: 4px;
}}
QLabel#HelperLabel {{
    font-size: 12px;
    color: {MUTED};
}}

/* ---------- inputs ---------- */
QLineEdit, QComboBox, QTextEdit, QPlainTextEdit, QListWidget {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 6px;
    selection-background-color: #cfe0fa;
    selection-color: {TEXT};
}}
QLineEdit, QComboBox {{
    min-height: 30px;
    padding: 0 8px;
}}
QLineEdit:read-only {{
    background: {BG};
}}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus, QListWidget:focus {{
    border: 1px solid {ACCENT};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_SOFT};
    selection-color: {TEXT};
}}
QListWidget {{
    padding: 4px;
}}
QListWidget::item {{
    padding: 4px 6px;
    border-radius: 4px;
}}
QListWidget::item:selected {{
    background: {ACCENT_SOFT};
    color: {TEXT};
}}
QListWidget::item:hover {{
    background: #f1f4f8;
}}
QPlainTextEdit#txtLog {{
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    background: #fbfcfd;
}}

/* ---------- editor ---------- */
QFrame#EditorCard {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 6px;
}}
QFrame#EditorToolbar {{
    background: {BG};
    border: none;
    border-bottom: 1px solid {BORDER};
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QFrame#ToolbarSeparator {{
    background: {BORDER};
    margin: 4px 4px;
}}
QLabel#HtmlStatus {{
    background: #fff6e0;
    color: #6b4e00;
    border-bottom: 1px solid #f0dfae;
    padding: 6px 10px;
    font-size: 12px;
}}
QTextEdit#lblBody {{
    border: none;
    border-radius: 0;
    padding: 8px;
}}

/* ---------- buttons ---------- */
QPushButton {{
    background: #ffffff;
    border: 1px solid #c9d0db;
    border-radius: 6px;
    padding: 0 12px;
    min-height: 30px;
    font-weight: 600;
}}
QPushButton:hover {{
    background: #f1f4f8;
    border-color: #b3bccb;
}}
QPushButton:pressed {{
    background: #e4e9f0;
}}
QPushButton:disabled {{
    color: #a3acba;
    background: #f6f7f9;
    border-color: {BORDER};
}}
QPushButton[variant="tool"] {{
    background: transparent;
    border: 1px solid transparent;
    min-height: 26px;
    min-width: 26px;
    padding: 0 8px;
    font-weight: 500;
}}
QPushButton[variant="tool"]:hover {{
    background: #e6eaf0;
}}
QPushButton[variant="tool"]:checked {{
    background: {ACCENT_SOFT};
    border-color: #b9cdee;
    color: {ACCENT};
}}
QPushButton[variant="primary"] {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: #ffffff;
    padding: 0 20px;
    min-height: 34px;
}}
QPushButton[variant="primary"]:hover {{
    background: {ACCENT_HOVER};
}}
QPushButton[variant="primary"]:pressed {{
    background: {ACCENT_PRESSED};
}}
QPushButton[variant="primary"]:disabled {{
    background: #9fb6da;
    border-color: #9fb6da;
    color: #eef3fb;
}}

/* ---------- action bar ---------- */
QFrame#ActionBar {{
    background: #ffffff;
    border-top: 1px solid {BORDER};
}}
QFrame#ModeSwitch {{
    border-left: 1px solid {BORDER};
    margin-left: 6px;
}}
QProgressBar {{
    min-height: 8px;
    max-height: 8px;
    background: #e4e8ee;
    border: none;
    border-radius: 4px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 4px;
}}

/* ---------- tabs ---------- */
QTabWidget#SideTabs::pane {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 8px;
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 7px 14px;
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    color: {ACCENT};
    border-bottom: 2px solid {ACCENT};
}}
QTabBar::tab:hover:!selected {{
    color: {TEXT};
}}

/* ---------- misc ---------- */
QCheckBox, QRadioButton {{
    spacing: 7px;
    background: transparent;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px;
    height: 14px;
    background: #ffffff;
    border: 1px solid #9aa5b5;
}}
QCheckBox::indicator {{
    border-radius: 3px;
}}
QRadioButton::indicator {{
    border-radius: 8px;
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {ACCENT};
}}
QCheckBox::indicator:checked {{
    background: {ACCENT};
    border-color: {ACCENT};
    image: url({CHECK_ICON});
}}
QRadioButton::indicator:checked {{
    background: #ffffff;
    border: 5px solid {ACCENT};
    width: 6px;
    height: 6px;
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background: #eef0f3;
    border-color: #c9d0db;
}}
QSplitter::handle {{
    background: transparent;
}}
QStatusBar {{
    background: {BG};
    color: {MUTED};
    font-size: 11px;
}}
QStatusBar::item {{
    border: none;
}}
QToolTip {{
    background: {TEXT};
    color: #ffffff;
    border: none;
    padding: 4px 8px;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: #c5ccd7;
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
"""
