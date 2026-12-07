"""周期 / 频率面板：同组相邻帧的时间差、频率、抖动与规律判定。"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHeaderView,
    QLabel,
    QSizePolicy,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..theme import Theme
from ..widgets import hbox, hint_label, section_label


class PeriodPanel(QFrame):
    address_changed = Signal(object)
    group_activated = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._rows: list[dict] = []
        self._keys: list[str] = []
        self._selected_key: str | None = None
        self._protocol = "auto"

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(7)

        head = hbox((0, 0, 0, 0), 8)
        head.addWidget(section_label("周期 / 频率"))
        head.addWidget(hint_label("同组相邻两帧"))
        head.addStretch(1)
        self.address_combo = QComboBox()
        self.address_combo.addItem("全部地址", None)
        self.address_combo.setToolTip("按 Modbus RTU 从站地址筛选周期和报文")
        self.address_combo.currentIndexChanged.connect(self._on_address_changed)
        head.addWidget(self.address_combo)
        self.address_combo.setVisible(False)
        self.only_regular = QCheckBox("只看规律")
        self.only_regular.toggled.connect(lambda _checked: self._sync())
        head.addWidget(self.only_regular)
        root.addLayout(head)

        self.stack = QStackedWidget()
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(
            ["分组", "次数", "周期 ms", "频率 Hz", "抖动 ms", "最近 ms", "规律"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(23)
        self.table.horizontalHeader().setFixedHeight(26)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for column, width in enumerate((0, 46, 76, 64, 64, 76, 50)):
            if column == 0:
                self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
            else:
                self.table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
                self.table.setColumnWidth(column, width)

        self.empty_label = QLabel("等待报文 · 连接设备或切到模拟模式")
        self.empty_label.setObjectName("hint")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.stack.addWidget(self.table)
        self.stack.addWidget(self.empty_label)
        root.addWidget(self.stack, 1)
        self.frame_preview = hint_label("选中分组可看最近一帧；双击定位报文")
        self.frame_preview.setWordWrap(False)
        self.frame_preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.frame_preview.setToolTip("选中分组可查看最近一帧的摘要和 HEX；双击定位到报文流")
        root.addWidget(self.frame_preview)
        self.table.currentCellChanged.connect(self._on_current_cell)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        self.setToolTip("周期取最近 40 个间隔的中位数；抖动低于 6% 判为规律。")

    # ---------------------------------------------------------- 对外
    def refresh(self, rows: list[dict]) -> None:
        self._rows = rows
        self._remember_selection()
        self._sync_addresses()
        self._sync()
        self._on_current_cell(self.table.currentRow(), 0, -1, -1)

    def set_protocol(self, protocol: str) -> None:
        self._protocol = protocol
        self._sync_addresses()
        self._sync()

    def clear(self) -> None:
        self._rows = []
        self._keys = []
        self._selected_key = None
        self.address_combo.blockSignals(True)
        self.address_combo.setCurrentIndex(0)
        self.address_combo.clear()
        self.address_combo.addItem("全部地址", None)
        self.address_combo.blockSignals(False)
        self.table.setRowCount(0)
        self.stack.setCurrentIndex(1)
        self.frame_preview.setText("选中分组可看最近一帧；双击定位报文")
        self.address_changed.emit(None)

    # ---------------------------------------------------------- 内部
    def _remember_selection(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        if item is not None:
            self._selected_key = item.data(Qt.ItemDataRole.UserRole)

    def _visible_rows(self) -> list[dict]:
        address = self.address_combo.currentData()
        return [row for row in self._rows
                if (not self.only_regular.isChecked() or row["regular"])
                and (address is None or (row.get("protocol") == "rtu" and row.get("addr") == address))]

    def _sync_addresses(self) -> None:
        addresses = sorted({row["addr"] for row in self._rows
                            if row.get("protocol") == "rtu" and row.get("addr") is not None})
        selected = self.address_combo.currentData()
        available = self._protocol == "modbus_rtu" or (self._protocol == "auto" and bool(addresses))
        self.address_combo.blockSignals(True)
        self.address_combo.clear()
        self.address_combo.addItem("全部地址", None)
        for address in addresses:
            self.address_combo.addItem(f"地址 0x{address:02X} ({address})", address)
        index = self.address_combo.findData(selected) if selected is not None and available else 0
        self.address_combo.setCurrentIndex(max(0, index))
        self.address_combo.blockSignals(False)
        self.address_combo.setVisible(available)
        if selected is not None and (index < 0 or not available):
            self.address_changed.emit(None)

    def _on_address_changed(self, _index: int) -> None:
        self._selected_key = None
        self.frame_preview.setText("选中分组可看最近一帧；双击定位报文")
        self.address_changed.emit(self.address_combo.currentData())
        self._sync()

    def _on_current_cell(self, row: int, _column: int, _prev_row: int, _prev_col: int) -> None:
        if row < 0:
            return
        item = self.table.item(row, 0)
        if item is None:
            return
        key = item.data(Qt.ItemDataRole.UserRole)
        self._selected_key = key
        group = next((entry for entry in self._rows if entry["key"] == key), None)
        frame = group.get("last_frame") if group else None
        if frame is not None:
            self.frame_preview.setText(f"最近帧 #{frame.index} · {frame.status_text} · {frame.summary} · HEX {frame.short_hex}")
            self.frame_preview.setToolTip(f"{frame.summary}\nHEX: {frame.hex_text}\n双击分组定位到报文流")

    def _on_double_click(self, row: int, _column: int) -> None:
        item = self.table.item(row, 0)
        if item is not None:
            self.group_activated.emit(item.data(Qt.ItemDataRole.UserRole))

    def _sync(self) -> None:
        rows = self._visible_rows()
        if not rows:
            if self._rows:
                self.empty_label.setText("当前筛选下没有分组 · 检查地址或取消“只看规律”")
            else:
                self.empty_label.setText("等待报文 · 连接设备或切到模拟模式")
            self.table.setRowCount(0)
            self._keys = []
            self.stack.setCurrentIndex(1)
            self.frame_preview.setText("选中分组可看最近一帧；双击定位报文")
            return
        self.stack.setCurrentIndex(0)
        keys = [row["key"] for row in rows]
        if keys != self._keys:
            self._rebuild(rows)
        else:
            self._update_rows(rows)

    def _rebuild(self, rows: list[dict]) -> None:
        self._keys = [row["key"] for row in rows]
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            label = QTableWidgetItem(row["label"])
            label.setData(Qt.ItemDataRole.UserRole, row["key"])
            label.setToolTip(row["label"])
            self.table.setItem(index, 0, label)
            self._make_int(index, 1, row["count"])
            self._make_num(index, 2, row["period_ms"], 1)
            self._make_num(index, 3, row["hz"], 2)
            self._make_num(index, 4, row["jitter_ms"], 1)
            self._make_num(index, 5, row["latest_ms"], 1)
            self._make_regular(index, row["regular"])
            if row["key"] == self._selected_key:
                self.table.selectRow(index)
        self.table.setUpdatesEnabled(True)

    def _update_rows(self, rows: list[dict]) -> None:
        self.table.setUpdatesEnabled(False)
        for index, row in enumerate(rows):
            label = self.table.item(index, 0)
            if label is None:
                continue
            label.setText(row["label"])
            label.setToolTip(row["label"])
            self._set_text(index, 1, str(row["count"]))
            self._set_num(index, 2, row["period_ms"], 1)
            self._set_num(index, 3, row["hz"], 2)
            self._set_num(index, 4, row["jitter_ms"], 1)
            self._set_num(index, 5, row["latest_ms"], 1)
            self._set_regular(index, row["regular"])
            if row["key"] == self._selected_key:
                self.table.selectRow(index)
        self.table.setUpdatesEnabled(True)

    def _make_int(self, row: int, column: int, value: int) -> None:
        item = QTableWidgetItem(str(value))
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setFont(Theme.mono(12))
        self.table.setItem(row, column, item)

    def _make_num(self, row: int, column: int, value: float | None, digits: int) -> None:
        item = QTableWidgetItem(self._num_text(value, digits))
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        item.setFont(Theme.mono(12))
        if value is None:
            item.setForeground(QColor(Theme.status_color("OK")))
        self.table.setItem(row, column, item)

    def _make_regular(self, row: int, regular: bool) -> None:
        item = QTableWidgetItem("规律" if regular else "—")
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self._paint_regular(item, regular)
        self.table.setItem(row, 6, item)

    def _set_text(self, row: int, column: int, text: str) -> None:
        item = self.table.item(row, column)
        if item is not None:
            item.setText(text)

    def _set_num(self, row: int, column: int, value: float | None, digits: int) -> None:
        item = self.table.item(row, column)
        if item is None:
            return
        item.setText(self._num_text(value, digits))
        if value is None:
            item.setForeground(QColor(Theme.status_color("OK")))
        else:
            item.setData(Qt.ItemDataRole.ForegroundRole, None)

    def _set_regular(self, row: int, regular: bool) -> None:
        item = self.table.item(row, 6)
        if item is None:
            return
        item.setText("规律" if regular else "—")
        self._paint_regular(item, regular)

    @staticmethod
    def _paint_regular(item: QTableWidgetItem, regular: bool) -> None:
        if regular:
            item.setForeground(QColor("#0A8F7F" if not Theme.dark else "#4FE3CC"))
        else:
            item.setForeground(QColor(Theme.status_color("OK")))

    @staticmethod
    def _num_text(value: float | None, digits: int) -> str:
        return "—" if value is None else f"{value:.{digits}f}"
