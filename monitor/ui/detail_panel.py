"""帧详情：状态、关键字段、原始十六进制。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..icons import icon
from ..model import Frame, fmt_ms, hexdump
from ..theme import Theme
from ..widgets import Chip, hbox, hint_label, section_label


class DetailPanel(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._frame: Frame | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(7)

        head = hbox((0, 0, 0, 0), 8)
        head.addWidget(section_label("帧详情"))
        self.badge = Chip("—")
        self.badge.setVisible(False)
        head.addWidget(self.badge)
        head.addStretch(1)
        self.copy_btn = QPushButton("复制 HEX")
        self.copy_btn.setObjectName("quiet")
        self.copy_btn.setIcon(icon("copy", 14))
        self.copy_btn.setEnabled(False)
        self.copy_btn.clicked.connect(self._copy_hex)
        head.addWidget(self.copy_btn)
        root.addLayout(head)

        self.meta = hint_label("选择一帧查看字段与原始字节")
        self.meta.setWordWrap(True)
        root.addWidget(self.meta)
        self.meta2 = hint_label("")
        self.meta2.setWordWrap(True)
        root.addWidget(self.meta2)

        split = QSplitter(Qt.Orientation.Vertical)
        split.setHandleWidth(8)
        split.setChildrenCollapsible(False)

        self.fields = QTableWidget(0, 2)
        self.fields.setObjectName("fields")
        self.fields.setShowGrid(False)
        self.fields.setAlternatingRowColors(True)
        self.fields.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.fields.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.fields.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.fields.verticalHeader().setVisible(False)
        self.fields.verticalHeader().setDefaultSectionSize(25)
        self.fields.horizontalHeader().setVisible(False)
        self.fields.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.fields.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.fields.setColumnWidth(0, 84)
        self.fields.setMinimumHeight(150)
        split.addWidget(self.fields)

        self.hex = QPlainTextEdit()
        self.hex.setObjectName("hex")
        self.hex.setReadOnly(True)
        self.hex.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.hex.setPlaceholderText("原始字节")
        split.addWidget(self.hex)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)
        root.addWidget(split, 1)
        self.hex_font_size = 14
        self.set_hex_font_size(self.hex_font_size)

        self.show_frame(None)

    def set_hex_font_size(self, size: int) -> None:
        """原始 HEX 转储字号；设置里调整后立即生效。"""

        self.hex_font_size = max(10, min(24, int(size)))
        self.hex.setStyleSheet(f"font-size: {self.hex_font_size}px;")

    # ---------------------------------------------------------- 对外
    def show_frame(self, frame: Frame | None) -> None:
        self._frame = frame
        if frame is None:
            self.badge.setVisible(False)
            self.meta.setText("选择一帧查看字段与原始字节")
            self.meta2.setText("")
            self.fields.setRowCount(0)
            self.hex.clear()
            self.copy_btn.setEnabled(False)
            return

        tone = {True: "warn", False: "ok"}[frame.status == "EXC"]
        if frame.status in ("CRC", "CHECK", "TRUNC", "NOISE", "TIMEOUT"):
            tone = "err"
        elif frame.status == "OK":
            tone = "ok"
        self.badge.set_tone(tone)
        self.badge.setText(frame.status_text)
        self.badge.setVisible(True)

        function = ""
        if frame.func is not None:
            from ..model import FUNC_NAMES

            function = f" · {FUNC_NAMES.get(frame.func & 0x7F, '')}"
        self.meta.setText(
            f"#{frame.index}   {frame.time_text}   {frame.role_text}{function}"
        )
        parts = [
            f"周期 {fmt_ms(frame.period_ms)} ms",
            f"间隔 {fmt_ms(frame.dt_ms)} ms",
        ]
        if frame.pair_text:
            parts.append(f"配对 {frame.pair_text}")
        self.meta2.setText("   ·   ".join(parts))

        rows = list(frame.fields)
        if frame.marked:
            rows.insert(0, ("人工标记", frame.mark_note or "问题帧"))
        if frame.note:
            rows.append(("备注", frame.note))
        self.fields.setRowCount(len(rows))
        for row, (name, value) in enumerate(rows):
            left = QTableWidgetItem(name)
            left.setForeground(QColor(Theme.status_color('OK')))
            right = QTableWidgetItem(value)
            self.fields.setItem(row, 0, left)
            self.fields.setItem(row, 1, right)

        self.hex.setPlainText(hexdump(frame.raw))
        self.copy_btn.setEnabled(True)

    # ---------------------------------------------------------- 内部
    def _copy_hex(self) -> None:
        if self._frame is None:
            return
        QGuiApplication.clipboard().setText(self._frame.hex_text)
