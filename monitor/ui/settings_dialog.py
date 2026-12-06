"""设置对话框：串口帧参数、原始 HEX 字号与快捷键。"""

from __future__ import annotations

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QKeySequenceEdit,
    QMessageBox,
    QPlainTextEdit,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..shortcuts import DEFAULT_SHORTCUTS, SHORTCUT_ACTIONS
from ..widgets import field_label, hint_label, section_label

_HEX_PREVIEW = (
    "0000  01 03 00 00 00 0A C5 CD\n"
    "0008  01 03 14 00 16 10 18 00"
)

_SPACE_TEXT = "Space"  # QKeySequence PortableText 里的空格键写法


class SettingsDialog(QDialog):
    def __init__(self, serial: dict, hex_font_size: int, table_font_size: int, shortcuts: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("设置")
        self.setMinimumWidth(560)
        self.resize(600, 450)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)
        root.addWidget(section_label("设置"))
        root.addWidget(hint_label(
            "串口帧参数在下次“开始监视”时生效；快捷键与 HEX 字号保存后立即生效。"
        ))

        tabs = QTabWidget()
        tabs.addTab(self._build_serial(serial), "串口")
        tabs.addTab(self._build_display(hex_font_size, table_font_size), "界面")
        tabs.addTab(self._build_shortcuts(shortcuts), "快捷键")
        root.addWidget(tabs, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.RestoreDefaults
        )
        save = buttons.button(QDialogButtonBox.StandardButton.Save)
        save.setText("保存")
        save.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        restore = buttons.button(QDialogButtonBox.StandardButton.RestoreDefaults)
        restore.setText("恢复默认")
        restore.clicked.connect(self._restore_defaults)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    # ---------------------------------------------------------- 串口
    def _build_serial(self, serial: dict) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(18, 18, 18, 18)
        form.setSpacing(12)

        self.bytesize = QComboBox()
        for bits in (8, 7, 6, 5):
            self.bytesize.addItem(f"{bits} 位", bits)
        self.parity = QComboBox()
        for text, value in (
            ("无校验", "None"),
            ("偶校验", "Even"),
            ("奇校验", "Odd"),
            ("标记", "Mark"),
            ("空格", "Space"),
        ):
            self.parity.addItem(text, value)
        self.stopbits = QComboBox()
        for text, value in (("1", 1.0), ("1.5", 1.5), ("2", 2.0)):
            self.stopbits.addItem(text, value)
        self.flow = QComboBox()
        for text, value in (
            ("无", "None"),
            ("RTS / CTS 硬件", "Hardware"),
            ("XON / XOFF 软件", "Software"),
        ):
            self.flow.addItem(text, value)
        for combo in (self.bytesize, self.parity, self.stopbits, self.flow):
            combo.setFixedWidth(190)

        _select(self.bytesize, int(serial.get("bytesize", 8)))
        _select(self.parity, str(serial.get("parity", "None")))
        _select(self.stopbits, float(serial.get("stopbits", 1.0)))
        _select(self.flow, str(serial.get("flow", "None")))

        form.addRow(field_label("数据位"), self.bytesize)
        form.addRow(field_label("校验位"), self.parity)
        form.addRow(field_label("停止位"), self.stopbits)
        form.addRow(field_label("流控"), self.flow)
        form.addRow(hint_label(
            "默认 8 数据位 / 无校验 / 1 停止位 / 无流控（8N1）。\n"
            "宇电 AIBus 通常为 8N1；若仪表设为偶校验，可将校验位改为“偶校验”。"
        ))
        return page

    # ---------------------------------------------------------- 界面
    def _build_display(self, hex_font_size: int, table_font_size: int) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(12)
        self.hex_size = QComboBox()
        for size in range(12, 23):
            self.hex_size.addItem(f"{size} px", size)
        _select(self.hex_size, max(12, min(22, int(hex_font_size))))
        self.hex_size.setFixedWidth(110)
        form.addRow(field_label("原始 HEX 字号"), self.hex_size)
        self.table_size = QComboBox()
        for size in range(12, 19):
            self.table_size.addItem(f"{size} px", size)
        _select(self.table_size, max(12, min(18, int(table_font_size))))
        self.table_size.setFixedWidth(110)
        form.addRow(field_label("报文表字号"), self.table_size)
        layout.addLayout(form)

        self.hex_preview = QPlainTextEdit(_HEX_PREVIEW)
        self.hex_preview.setObjectName("hex")
        self.hex_preview.setReadOnly(True)
        self.hex_preview.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.hex_preview.setFixedHeight(96)
        self.hex_size.currentIndexChanged.connect(
            lambda _index: self._sync_preview(self.hex_size.currentData())
        )
        layout.addWidget(self.hex_preview)
        layout.addWidget(hint_label("报文表字号同时调整行高，适合现场长时间查看。"))
        layout.addStretch(1)
        self._sync_preview(self.hex_size.currentData())
        return page

    def _sync_preview(self, size: int) -> None:
        self.hex_preview.setStyleSheet(f"font-size: {int(size)}px;")

    # ---------------------------------------------------------- 快捷键
    def _build_shortcuts(self, shortcuts: dict) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        form = QFormLayout()
        form.setSpacing(8)
        self.shortcut_edits: dict[str, QKeySequenceEdit] = {}
        for key, label in SHORTCUT_ACTIONS:
            edit = QKeySequenceEdit(
                QKeySequence(shortcuts.get(key, DEFAULT_SHORTCUTS.get(key, "")))
            )
            edit.setToolTip("点击后直接按组合键；按 Backspace 可清空")
            self.shortcut_edits[key] = edit
            form.addRow(field_label(label), edit)
        layout.addLayout(form)
        layout.addWidget(hint_label(
            "点击输入框后直接按组合键；留空表示不绑定。重复的快捷键无法保存；"
            "空格固定用于暂停 / 继续显示（输入框内仍可正常输入空格）。"
        ))
        layout.addStretch(1)
        return page

    # ---------------------------------------------------------- 结果
    def _restore_defaults(self) -> None:
        _select(self.bytesize, 8)
        _select(self.parity, "None")
        _select(self.stopbits, 1.0)
        _select(self.flow, "None")
        _select(self.hex_size, 14)
        _select(self.table_size, 14)
        for key, edit in self.shortcut_edits.items():
            edit.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS.get(key, "")))

    def _on_accept(self) -> None:
        seen: dict[str, str] = {}
        for key, label in SHORTCUT_ACTIONS:
            text = _portable(self.shortcut_edits[key].keySequence())
            if not text:
                continue
            if text == _SPACE_TEXT and key != "pause":
                QMessageBox.warning(
                    self,
                    "快捷键被占用",
                    f"“{label}”不能用空格：空格固定用于暂停 / 继续显示，"
                    "请换一个组合键。",
                )
                return
            if text in seen:
                QMessageBox.warning(
                    self,
                    "快捷键重复",
                    f"“{label}”和“{seen[text]}”使用了同一个快捷键：{text}\n"
                    "请修改其中一个后再保存。",
                )
                return
            seen[text] = label
        self.accept()

    def values(self) -> dict:
        return {
            "serial": {
                "bytesize": int(self.bytesize.currentData()),
                "parity": str(self.parity.currentData()),
                "stopbits": float(self.stopbits.currentData()),
                "flow": str(self.flow.currentData()),
            },
            "hex_font_size": int(self.hex_size.currentData()),
            "table_font_size": int(self.table_size.currentData()),
            "shortcuts": {
                key: _portable(edit.keySequence())
                for key, edit in self.shortcut_edits.items()
            },
        }


def _select(combo: QComboBox, value) -> None:
    index = combo.findData(value)
    if index >= 0:
        combo.setCurrentIndex(index)


def _portable(sequence: QKeySequence) -> str:
    return sequence.toString(QKeySequence.SequenceFormat.PortableText)
