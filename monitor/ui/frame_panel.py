"""报文流面板：表格、过滤、暂停、自动滚动与空状态。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from ..icons import icon
from ..table_model import COLUMN_SPECS, FrameFilterProxy, FrameTableModel
from ..widgets import hbox, hint_label, section_label


class FramePanel(QFrame):
    selection_changed = Signal(object)
    pause_toggled = Signal(bool)
    clear_requested = Signal()
    export_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.model = FrameTableModel(self)
        self.proxy = FrameFilterProxy(self)
        self.proxy.setSourceModel(self.model)
        self._compact = False

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(8)
        root.addLayout(self._build_header())
        root.addWidget(self._build_table(), 1)

        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(180)
        self._filter_timer.timeout.connect(self._apply_filter)

        self.model.modelReset.connect(self._sync_state)

    # ---------------------------------------------------------- 构建
    def _build_header(self) -> QHBoxLayout:
        row = hbox((0, 0, 0, 0), 8)
        title = section_label("报文流")
        title.setToolTip("周期 = 同组相邻两帧的时间差；配对 = 请求到响应的时间。")
        row.addWidget(title)

        self.count_label = hint_label("0 帧")
        self.count_label.setWordWrap(False)
        row.addWidget(self.count_label)
        row.addStretch(1)

        self.search = QLineEdit()
        self.search.setObjectName("search")
        self.search.setPlaceholderText("搜索 地址 / 功能 / HEX")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(198)
        self.search.textChanged.connect(lambda _text: self._filter_timer.start())
        row.addWidget(self.search)

        self.only_errors = QCheckBox("仅异常")
        self.only_errors.setToolTip("只显示 CRC 错、校验错、断帧、噪声、异常响应和超时")
        self.only_errors.toggled.connect(self._on_only_errors)
        row.addWidget(self.only_errors)

        self.hex_mode = QCheckBox("HEX")
        self.hex_mode.setToolTip("摘要列显示原始十六进制；关闭后显示解码摘要")
        self.hex_mode.toggled.connect(self._on_hex_mode)
        row.addWidget(self.hex_mode)

        self.auto_scroll = QCheckBox("跟随")
        self.auto_scroll.setToolTip("自动滚动到最新一帧")
        self.auto_scroll.setChecked(True)
        row.addWidget(self.auto_scroll)

        self.pause_btn = QPushButton("暂停")
        self.pause_btn.setObjectName("pause")
        self.pause_btn.setCheckable(True)
        self.pause_btn.setIcon(icon("pause", 14))
        self.pause_btn.clicked.connect(
            lambda _checked=False: self.pause_toggled.emit(self.pause_btn.isChecked())
        )
        self.pause_btn.setToolTip("暂停 / 继续显示（Ctrl+P 或 空格）")
        row.addWidget(self.pause_btn)

        self.clear_btn = QPushButton("清空")
        self.clear_btn.setObjectName("quiet")
        self.clear_btn.setIcon(icon("trash", 14))
        self.clear_btn.setToolTip("清空报文（Ctrl+L）")
        self.clear_btn.clicked.connect(self.clear_requested.emit)
        row.addWidget(self.clear_btn)

        self.export_btn = QPushButton("导出")
        self.export_btn.setObjectName("quiet")
        self.export_btn.setIcon(icon("download", 14))
        self.export_btn.setToolTip("导出 CSV（Ctrl+E）")
        self.export_btn.clicked.connect(self.export_requested.emit)
        row.addWidget(self.export_btn)
        return row

    def _build_table(self) -> QTableView:
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setObjectName("frameTable")
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(25)
        self.table.horizontalHeader().setFixedHeight(30)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.horizontalHeader().setHighlightSections(False)

        header = self.table.horizontalHeader()
        for index, (_title, width) in enumerate(COLUMN_SPECS):
            if index == 6:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(index, QHeaderView.ResizeMode.Interactive)
                self.table.setColumnWidth(index, width)

        self.table.selectionModel().currentRowChanged.connect(self._on_current_row)

        self.empty = QLabel("还没有报文 · 点“开始监视”，或把数据源切到“模拟模式”", self.table.viewport())
        self.empty.setObjectName("hint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.table.viewport().installEventFilter(self)

        self._sync_empty()
        return self.table

    # ---------------------------------------------------------- 对外
    def append_frames(self, frames) -> None:
        if not frames:
            return
        bar = self.table.verticalScrollBar()
        step = max(1, self.table.verticalHeader().defaultSectionSize())
        at_bottom = bar.value() >= bar.maximum() - step
        self.model.append_many(frames)
        if self.auto_scroll.isChecked() and at_bottom:
            self._follow_latest()
        self._sync_state()

    def _follow_latest(self) -> None:
        """滚到最新，并把顶部对齐到整行，避免表头下露出半截文字。"""

        self.table.scrollToBottom()
        bar = self.table.verticalScrollBar()
        step = max(1, self.table.verticalHeader().defaultSectionSize())
        offset = bar.value() % step
        if offset:
            bar.setValue(max(bar.minimum(), bar.value() - offset))

    def update_frame(self, frame) -> None:
        self.update_many([frame])

    def update_many(self, frames) -> None:
        if not frames:
            return
        self.model.update_many(frames)
        self._sync_state()

    def clear(self) -> None:
        self.model.clear()
        self._sync_state()
        self.selection_changed.emit(None)

    def current_frame(self):
        index = self.table.currentIndex()
        if not index.isValid():
            return None
        source = self.proxy.mapToSource(index)
        return self.model.frame_at(source.row())

    def set_paused(self, paused: bool) -> None:
        self.pause_btn.setChecked(paused)
        self.pause_btn.setText("" if self._compact else ("继续" if paused else "暂停"))
        self.pause_btn.setIcon(icon("play" if paused else "pause", 14, "#A97016" if paused else "#7C8CA0"))

    def select_latest(self) -> None:
        self._follow_latest()

    # ---------------------------------------------------------- 内部
    def _on_current_row(self, current: QModelIndex, _previous: QModelIndex) -> None:
        source = self.proxy.mapToSource(current)
        frame = self.model.frame_at(source.row()) if current.isValid() else None
        self.selection_changed.emit(frame)

    def _on_only_errors(self, enabled: bool) -> None:
        self.proxy.set_only_errors(enabled)

    def _on_hex_mode(self, enabled: bool) -> None:
        self.model.set_show_hex(enabled)

    def _apply_filter(self) -> None:
        self.proxy.set_text(self.search.text())
        self._sync_state()

    def _sync_state(self, *_args) -> None:
        total = self.model.rowCount()
        visible = self.proxy.rowCount()
        self.count_label.setText(f"{total} 帧")
        self.count_label.setToolTip(
            f"当前显示 {visible} / {total} 帧" if visible != total else "已接收帧数"
        )
        self._sync_empty()

    def _sync_empty(self) -> None:
        has_rows = self.proxy.rowCount() > 0
        self.empty.setVisible(not has_rows)
        if not has_rows:
            if self.model.rowCount() > 0:
                self.empty.setText("没有匹配的帧 · 换个搜索词或取消“只看异常”")
            else:
                self.empty.setText("还没有报文 · 点“开始监视”，或把数据源切到“模拟模式”")
            self._place_empty()

    def _place_empty(self) -> None:
        self.empty.setGeometry(self.table.viewport().rect())

    def _update_compact(self) -> None:
        compact = self.width() < 770
        if compact == self._compact:
            return
        self._compact = compact
        self.search.setFixedWidth(150 if compact else 198)
        if compact:
            self.pause_btn.setText("")
            self.pause_btn.setFixedWidth(34)
            self.clear_btn.setText("")
            self.clear_btn.setFixedWidth(34)
            self.export_btn.setText("")
            self.export_btn.setFixedWidth(34)
        else:
            self.pause_btn.setText("继续" if self.pause_btn.isChecked() else "暂停")
            self.clear_btn.setText("清空")
            self.export_btn.setText("导出")
            for button in (self.pause_btn, self.clear_btn, self.export_btn):
                button.setMinimumWidth(0)
                button.setMaximumWidth(16777215)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.table.viewport() and event.type() == QEvent.Type.Resize:
            self._place_empty()
        return super().eventFilter(obj, event)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._update_compact()
        super().resizeEvent(event)
        self._place_empty()
