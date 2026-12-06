"""界面视觉：明亮 / 深色两套 QSS（白色大圆角卡片 + 青绿强调色）。"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PySide6.QtGui import QFont


def _assets_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "monitor" / "assets"
    return Path(__file__).resolve().parent / "assets"


ASSETS = _assets_dir().as_posix()


class Theme:
    """调色板与字体。深色模式下颜色查询会跟着切换。"""

    dark = False

    font_family = "Microsoft YaHei UI"
    font_families = ["Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "sans-serif"]
    mono_family = "Consolas"
    mono_families = ["Consolas", "Cascadia Mono", "Courier New", "monospace"]
    font_size = 13

    @classmethod
    def set_dark(cls, dark: bool) -> None:
        cls.dark = bool(dark)

    @classmethod
    def font(cls, size: int | None = None, bold: bool = False) -> QFont:
        font = QFont()
        font.setFamilies(cls.font_families)
        font.setPixelSize(size or cls.font_size)
        font.setBold(bold)
        font.setKerning(True)
        font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    @classmethod
    def mono(cls, size: int = 12, bold: bool = False) -> QFont:
        font = QFont()
        font.setFamilies(cls.mono_families)
        font.setPixelSize(size)
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setBold(bold)
        font.setKerning(True)
        font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        return font

    @classmethod
    def status_color(cls, status: str) -> str:
        table = {
            "OK": ("#6B7C8F", "#93A4B8"),
            "CRC": ("#CF4456", "#F07886"),
            "CHECK": ("#CF4456", "#F07886"),
            "TRUNC": ("#CF4456", "#F07886"),
            "NOISE": ("#CF4456", "#F07886"),
            "TIMEOUT": ("#CF4456", "#F07886"),
            "EXC": ("#B7791F", "#E8A94E"),
            "SENT": ("#0A88B8", "#4FBFE8"),
        }
        light, dark = table.get(status, ("#6B7C8F", "#93A4B8"))
        return dark if cls.dark else light

    @classmethod
    def role_color(cls, role: str) -> str:
        table = {
            "REQ": ("#0A88B8", "#4FBFE8"),
            "RSP": ("#7A5AF5", "#A996FF"),
            "?": ("#8B98A9", "#71809A"),
        }
        light, dark = table.get(role, ("#8B98A9", "#71809A"))
        return dark if cls.dark else light


LIGHT_QSS = """
* { outline: none; }
QWidget {
    color: #253247;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QMainWindow, QWidget#root {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 #fbfdff, stop:1 #eef6fa);
}
QDialog, QMessageBox { background: #ffffff; }
QToolTip {
    background: #26364a; color: #ffffff; border: none;
    border-radius: 6px; padding: 6px 9px; font-size: 13px;
}
QFrame#topBar, QFrame#card {
    background: #ffffff;
    border: 1px solid #e2ebf3;
    border-radius: 16px;
}
QFrame#sep { background: #eef3f8; border: 0px; }
QLabel#brand { font-size: 20px; font-weight: 700; color: #102b47; }
QLabel#subtitle { color: #7b8899; font-size: 12px; }
QLabel#sectionTitle { color: #0a8f7f; font-size: 14px; font-weight: 700; }
QLabel#field { color: #2f4057; font-weight: 700; font-size: 13px; }
QLabel#muted { color: #7b8899; font-size: 13px; }
QLabel#hint { color: #8b98a9; font-size: 12px; }
QLabel#mono { font-family: Consolas, "Cascadia Mono", monospace; }
QLabel#pill {
    background: #f1f6f9; color: #6c7a8b;
    border: 1px solid #dde4ec; border-radius: 11px;
    padding: 4px 12px; font-size: 12px; font-weight: 700;
}
QLabel#pill[online="true"] {
    background: #e6f7f2; color: #08796b;
    border-color: #bfe8dd;
}
QLabel#chip {
    background: #f1f6f9; color: #5d6e82;
    border: 1px solid #e2ebf3; border-radius: 10px;
    padding: 3px 10px; font-size: 12px; font-weight: 700;
    font-family: Consolas, "Microsoft YaHei UI";
}
QLabel#chip[tone="ok"] { background: #e6f7f2; border-color: #bfe8dd; color: #08796b; }
QLabel#chip[tone="warn"] { background: #fff7e8; border-color: #f2dfbc; color: #a97016; }
QLabel#chip[tone="err"] { background: #fff1f3; border-color: #f0c9ce; color: #cf4456; }
QPushButton {
    background: #fbfdff;
    border: 1px solid #d7e2ec;
    border-radius: 10px;
    padding: 6px 13px;
    min-height: 22px;
    color: #36465c;
    font-size: 13px;
}
QPushButton:hover { background: #f0f8fb; border-color: #8cbdd2; color: #0a6c86; }
QPushButton:pressed { background: #e4f1f7; }
QPushButton:disabled { color: #a9b3c0; background: #f3f5f8; border-color: #e2e7ed; }
QPushButton#primary {
    background: #0aa88f; border-color: #0aa88f;
    color: #ffffff; font-weight: 700;
}
QPushButton#primary:hover { background: #16bfa4; border-color: #16bfa4; }
QPushButton#primary:pressed { background: #088c77; border-color: #088c77; }
QPushButton#primary:disabled { background: #a9ded3; border-color: #a9ded3; color: #f0fffb; }
QPushButton#connect[running="true"] {
    background: #fff7f7; border-color: #f0c9ce; color: #cf4456;
}
QPushButton#connect[running="true"]:hover { background: #ffeded; border-color: #e6a4ad; }
QPushButton#record:checked {
    background: #fff1f3; border-color: #f0c9ce; color: #cf4456; font-weight: 700;
}
QPushButton#pause:checked {
    background: #fff7e8; border-color: #f2dfbc; color: #a97016; font-weight: 700;
}
QPushButton#quiet, QToolButton#quiet {
    background: transparent; border-color: transparent;
    color: #5d6e82; padding: 4px 8px;
}
QPushButton#quiet:hover, QToolButton#quiet:hover { background: #eef4f8; color: #0a6c86; }
QPushButton#quiet:checked, QToolButton#quiet:checked {
    background: #e6f7f2; border-color: #bfe8dd; color: #08796b; font-weight: 700;
}
QPushButton#danger { background: #fff7f7; border-color: #f0c9ce; color: #cf4456; }
QPushButton#danger:hover { background: #ffeded; border-color: #e6a4ad; }
QToolButton#iconBtn {
    background: transparent; border: 1px solid transparent;
    border-radius: 8px; padding: 0px;
}
QToolButton#iconBtn:hover { background: #eef4f8; border-color: #d7e2ec; }
QLineEdit, QComboBox, QSpinBox {
    background: #ffffff;
    border: 1px solid #d7e2ec;
    border-radius: 9px;
    padding: 4px 9px;
    min-height: 24px;
    selection-background-color: #bdeee3;
    selection-color: #143c36;
    font-size: 13px;
}
QLineEdit:hover, QComboBox:hover, QSpinBox:hover { border-color: #8cbdd2; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #0aa88f; }
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled {
    background: #f3f5f8; color: #a9b3c0; border-color: #e2e7ed;
}
QLineEdit#search { padding-left: 10px; }
QComboBox::drop-down { border: none; width: 22px; }
QSpinBox::up-button, QSpinBox::down-button { width: 0px; border: 0px; }
QComboBox::down-arrow {
    image: none;
    width: 0px; height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid #7b8899;
    margin-right: 6px;
}
QComboBox QAbstractItemView {
    background: #ffffff;
    border: 1px solid #d3dde7;
    border-radius: 8px;
    padding: 4px;
    selection-background-color: #d9f4ee;
    selection-color: #0a6f62;
}
QCheckBox { spacing: 5px; color: #4b6078; font-size: 13px; }
QCheckBox::indicator {
    width: 16px; height: 16px;
    border-radius: 4px;
    border: 1.5px solid #c3cedd;
    background: #ffffff;
}
QCheckBox::indicator:hover { border-color: #8cbdd2; }
QCheckBox::indicator:checked { background: #0aa88f; border-color: #0aa88f; }
QTableView {
    background: #ffffff;
    border: 0px;
    alternate-background-color: #fafcfe;
    selection-background-color: #e6f7f2;
    selection-color: #0a6f62;
    gridline-color: transparent;
}
QTableView::item { padding: 2px 5px; border: 0px; }
QTableView::item:selected { background: #e6f7f2; color: #0a6f62; }
QHeaderView { background: #ffffff; }
QHeaderView::section {
    background: #f7fafc;
    color: #7b8899;
    border: 0px;
    border-bottom: 1px solid #e2ebf3;
    border-right: 1px solid #eef3f8;
    padding: 6px 6px;
    font-size: 12px;
    font-weight: 700;
}
QTableCornerButton::section { background: #f7fafc; border: 0px; }
QPlainTextEdit#hex {
    background: #fbfdff;
    border: 1px solid #e8eff5;
    border-radius: 10px;
    color: #3c4d63;
    font-family: Consolas, "Cascadia Mono", monospace;
    font-size: 14px;
    padding: 7px;
    selection-background-color: #bdeee3;
}
QTableWidget#fields {
    background: transparent;
    border: 0px;
    gridline-color: #eef3f8;
    selection-background-color: transparent;
    selection-color: #253247;
}
QTableWidget#fields::item { padding: 4px 6px; border: 0px; }
QScrollBar:vertical { width: 10px; background: transparent; margin: 2px; }
QScrollBar::handle:vertical { background: #c3ccd6; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #a9b6c4; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar:horizontal { height: 10px; background: transparent; margin: 2px; }
QScrollBar::handle:horizontal { background: #c3ccd6; border-radius: 4px; min-width: 30px; }
QScrollBar::handle:horizontal:hover { background: #a9b6c4; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QSplitter::handle { background: transparent; }
QStackedWidget, QWidget#paramPage { background: transparent; }
QMenu {
    background: #ffffff; border: 1px solid #e1e8f2; border-radius: 8px; padding: 6px;
}
QMenu::item { padding: 7px 24px 7px 18px; border-radius: 6px; color: #364a61; }
QMenu::item:selected { background: #eef5ff; color: #1f67c7; }
QMenu::separator { height: 1px; background: #eceff4; margin: 5px 8px; }
QTabWidget::pane {
    border: 1px solid #e2ebf3;
    border-radius: 10px;
    background: #ffffff;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: #5d6e82;
    padding: 7px 16px;
    margin-right: 4px;
    border-radius: 8px;
}
QTabBar::tab:hover { background: #eef4f8; }
QTabBar::tab:selected { background: #e6f7f2; color: #08796b; font-weight: 700; }
QStatusBar { background: transparent; }
"""

# 深色主题配色映射（保持选择器完全一致）
_DARK_MAP = {
    "#f5f9fc": "#0c111b",
    "#fbfdff": "#0d1420",
    "#eef6fa": "#0a1019",
    "#ffffff": "#121a27",
    "#f7fafc": "#131d2b",
    "#fafcfe": "#101825",
    "#f1f6f9": "#131d2b",
    "#f3f5f8": "#141b27",
    "#e2ebf3": "#2b3b50",
    "#eef3f8": "#223044",
    "#e8eff5": "#29374b",
    "#d7e2ec": "#2a384d",
    "#dde4ec": "#26364b",
    "#d3dde7": "#2b3b50",
    "#e2e7ed": "#202a39",
    "#eef4f8": "#182538",
    "#e4f1f7": "#152032",
    "#f0f8fb": "#1a2536",
    "#eef5ff": "#2a2d2e",
    "#e3f5f1": "#173b3a",
    "#e6f7f2": "#173b3a",
    "#bfe8dd": "#235a55",
    "#bdeee3": "#155e56",
    "#d9f4ee": "#183b42",
    "#253247": "#dce5f2",
    "#2f4057": "#dbe6f4",
    "#36465c": "#dbe6f4",
    "#4b6078": "#93a2b7",
    "#5d6e82": "#93a2b7",
    "#6c7a8b": "#8290a3",
    "#7b8899": "#8290a3",
    "#8b98a9": "#71809a",
    "#a9b3c0": "#566277",
    "#3c4d63": "#b8c8db",
    "#102b47": "#f4f8ff",
    "#0aa88f": "#00bfa5",
    "#16bfa4": "#1bd7bc",
    "#088c77": "#00a58f",
    "#0a8f7f": "#23d5bc",
    "#0a6c86": "#4fd1c5",
    "#0a6f62": "#4fe3cc",
    "#08796b": "#4fe3cc",
    "#143c36": "#eafffb",
    "#c3cedd": "#6b6b6b",
    "#c3ccd6": "#2c394b",
    "#a9b6c4": "#3a4b61",
    "#e1e8f2": "#2b3b50",
    "#eceff4": "#3c3c3c",
    "#a9ded3": "#1d4a44",
    "#f0fffb": "#7fa8a1",
    "#cf4456": "#ff7e8d",
    "#fff7f7": "#241820",
    "#f0c9ce": "#4a2b33",
    "#e6a4ad": "#6a3b46",
    "#ffeded": "#331f28",
    "#fff1f3": "#241820",
    "#fff7e8": "#2b2416",
    "#f2dfbc": "#4a3b20",
    "#a97016": "#e8a94e",
    "#8cbdd2": "#3c506b",
    "#26364a": "#202a3a",
}


def _build_dark() -> str:
    return re.sub(
        r"#[0-9a-fA-F]{6}",
        lambda m: _DARK_MAP.get(m.group(0).lower(), m.group(0)),
        LIGHT_QSS,
    )


DARK_QSS = _build_dark()


def style_sheet(dark: bool = False) -> str:
    base = DARK_QSS if dark else LIGHT_QSS
    arrow = "chevron_down_light.svg" if dark else "chevron_down.svg"
    override = (
        "\nQComboBox::down-arrow {"
        f' image: url("{ASSETS}/{arrow}");'
        " width: 10px; height: 6px; border: none; margin-right: 7px; }\n"
        "QCheckBox::indicator:checked {"
        f' image: url("{ASSETS}/check.svg"); }}'
    )
    return base + override
