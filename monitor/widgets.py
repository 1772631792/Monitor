"""可复用的界面部件：卡片、胶囊、状态块与布局助手。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .theme import Theme


def vbox(margins=(0, 0, 0, 0), spacing=8) -> QVBoxLayout:
    layout = QVBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def hbox(margins=(0, 0, 0, 0), spacing=8) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return layout


def section_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("sectionTitle")
    return label


def muted_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    return label


def hint_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setObjectName("hint")
    label.setWordWrap(True)
    return label


def field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("field")
    return label


class Card(QFrame):
    """白底大圆角卡片，纵向排列内容。"""

    def __init__(self, parent: QWidget | None = None, spacing: int = 8):
        super().__init__(parent)
        self.setObjectName("card")
        self.body = vbox((16, 12, 16, 12), spacing)
        self.setLayout(self.body)

    def add(self, widget: QWidget) -> QWidget:
        self.body.addWidget(widget)
        return widget

    def add_layout(self, layout) -> None:
        self.body.addLayout(layout)


class StatusPill(QLabel):
    """连接状态胶囊。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("pill")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_online(False)

    def set_online(self, online: bool, text: str | None = None) -> None:
        self.setText(text or ("已连接" if online else "未连接"))
        self.setProperty("online", "true" if online else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class Chip(QLabel):
    """状态栏里的轻量数值块，tone 可取 ok / warn / err。"""

    def __init__(self, text: str = "", tone: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        self.setObjectName("chip")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_tone(tone)

    def set_tone(self, tone: str) -> None:
        if self.property("tone") != tone:
            self.setProperty("tone", tone)
            self.style().unpolish(self)
            self.style().polish(self)


class StatChip(QWidget):
    """标题 + 数值的小统计块（用于周期面板顶部）。"""

    def __init__(self, title: str, value: str = "—", parent: QWidget | None = None):
        super().__init__(parent)
        layout = vbox((0, 0, 0, 0), 2)
        self.caption = hint_label(title)
        self.value = QLabel(value)
        self.value.setObjectName("mono")
        self.value.setStyleSheet("font-size:17px;font-weight:700;color:#0a8f7f;")
        layout.addWidget(self.caption)
        layout.addWidget(self.value)
        self.setLayout(layout)

    def set_value(self, text: str) -> None:
        self.value.setText(text)


class Sep(QFrame):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("sep")
        self.setFixedHeight(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
