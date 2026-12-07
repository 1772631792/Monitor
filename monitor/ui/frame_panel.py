"""报文流面板：表格、过滤、暂停、自动滚动与空状态。"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QModelIndex, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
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
    import_requested = Signal()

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
        root.addLayout(self._build_marks())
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

        self.import_btn = QPushButton("导入 CSV")
        self.import_btn.setObjectName("quiet")
        self.import_btn.setIcon(icon("folder", 14))
        self.import_btn.setToolTip("导入此前导出的帧 CSV，继续查看和编辑标记")
        self.import_btn.clicked.connect(self.import_requested.emit)
        row.addWidget(self.import_btn)

        self.export_btn = QPushButton("导出 CSV")
        self.export_btn.setObjectName("quiet")
        self.export_btn.setIcon(icon("download", 14))
        self.export_btn.setToolTip("导出帧、人工标记和备注（Ctrl+E）")
        self.export_btn.clicked.connect(self.export_requested.emit)
        row.addWidget(self.export_btn)
        return row

    def _build_marks(self) -> QHBoxLayout:
        row = hbox((0, 0, 0, 0), 8)
        self.mark_count = hint_label("人工标记 0")
        row.addWidget(self.mark_count)
        self.only_marked = QCheckBox("仅标记")
        self.only_marked.setToolTip("只看右键标记的问题帧")
        self.only_marked.toggled.connect(self._on_only_marked)
        row.addWidget(self.only_marked)
        self.prev_mark_btn = QPushButton("上一个")
        self.prev_mark_btn.setObjectName("quiet")
        self.prev_mark_btn.clicked.connect(lambda: self.jump_mark(-1))
        row.addWidget(self.prev_mark_btn)
        self.next_mark_btn = QPushButton("下一个")
        self.next_mark_btn.setObjectName("quiet")
        self.next_mark_btn.clicked.connect(lambda: self.jump_mark(1))
        row.addWidget(self.next_mark_btn)
        self.group_filter_btn = QPushButton()
        self.group_filter_btn.setObjectName("quiet")
        self.group_filter_btn.setToolTip("清除分组筛选，显示其他报文")
        self.group_filter_btn.clicked.connect(lambda: self.show_group(None))
        self.group_filter_btn.setVisible(False)
        row.addWidget(self.group_filter_btn)
        row.addStretch(1)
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
        self.table.verticalHeader().setDefaultSectionSize(28)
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
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)

        self.empty = QLabel("还没有报文 · 点“开始监视”，或把数据源切到“模拟模式”", self.table.viewport())
        self.empty.setObjectName("hint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.table.viewport().installEventFilter(self)

        self._sync_empty()
        return self.table

    # ---------------------------------------------------------- 对外
    def set_table_font_size(self, size: int) -> None:
        self.model.set_font_size(size)
        self.table.verticalHeader().setDefaultSectionSize(max(26, int(size) + 14))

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
        self.only_marked.setChecked(False)
        self.show_group(None)
        self._sync_state()
        self.selection_changed.emit(None)

    def load_frames(self, frames) -> None:
        self.show_group(None)
        self.search.clear()
        self.only_errors.setChecked(False)
        self.only_marked.setChecked(False)
        self._apply_filter()
        self.model.clear()
        self.model.trim_enabled = False
        self.append_frames(frames)
        if self.model.marked_count:
            self.jump_mark(1, from_start=True)

    def jump_mark(self, direction: int, from_start: bool = False) -> None:
        marked = [frame.index for frame in self.model.frames if frame.marked]
        if not marked:
            return
        current = self.current_frame()
        current_index = 0 if from_start else (current.index if current else 0)
        target = next((index for index in marked if index > current_index), marked[0]) if direction > 0 else next(
            (index for index in reversed(marked) if index < current_index), marked[-1]
        )
        self.search.clear()
        self.only_errors.setChecked(False)
        self.only_marked.setChecked(True)
        self._apply_filter()
        source_row = self.model._rows.get(target)
        if source_row is None:
            return
        proxy_index = self.proxy.mapFromSource(self.model.index(source_row, 0))
        if proxy_index.isValid():
            self.auto_scroll.setChecked(False)
            self.table.setCurrentIndex(proxy_index)
            self.table.scrollTo(proxy_index, QAbstractItemView.ScrollHint.PositionAtCenter)

    def _show_context_menu(self, position) -> None:
        index = self.table.indexAt(position)
        if not index.isValid():
            return
        self.table.setCurrentIndex(index)
        frame = self.current_frame()
        if frame is None:
            return
        menu = QMenu(self)
        if not frame.marked:
            menu.addAction("★ 标记为问题帧", lambda: self._set_mark(frame, True, ""))
        else:
            menu.addAction("编辑标记备注…", lambda: self._edit_mark_note(frame))
            menu.addAction("取消标记", lambda: self._set_mark(frame, False, ""))
        menu.exec(self.table.viewport().mapToGlobal(position))

    def _edit_mark_note(self, frame) -> None:
        note, accepted = QInputDialog.getMultiLineText(
            self, "标记备注", f"第 {frame.index} 帧的问题说明", frame.mark_note
        )
        if accepted:
            self._set_mark(frame, True, note.strip())

    def _set_mark(self, frame, marked: bool, note: str) -> None:
        self.model.set_mark(frame, marked, note)
        self.proxy.refresh_mark()
        self._sync_state()
        self.selection_changed.emit(self.current_frame())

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

    def set_protocol(self, protocol: str) -> None:
        """CAN 的 29 位 ID 比 Modbus 地址长，单独放宽地址列。"""
        self.table.setColumnWidth(4, 96 if protocol == "can" else 52)

    def set_address_filter(self, address: int | None) -> None:
        self.show_group(None)
        self.proxy.set_address(address)
        self._sync_state()

    def show_group(self, key: str | None) -> None:
        self.proxy.set_group(key)
        self.group_filter_btn.setText("分组筛选 ×")
        self.group_filter_btn.setVisible(bool(key))
        if key:
            self.search.clear()
            self.only_errors.setChecked(False)
            self.only_marked.setChecked(False)
            self._apply_filter()
            if self.proxy.rowCount():
                self.auto_scroll.setChecked(False)
                index = self.proxy.index(self.proxy.rowCount() - 1, 0)
                self.table.setCurrentIndex(index)
                self.table.scrollTo(index, QAbstractItemView.ScrollHint.PositionAtCenter)
        self._sync_state()

    # ---------------------------------------------------------- 内部
    def _on_current_row(self, current: QModelIndex, _previous: QModelIndex) -> None:
        source = self.proxy.mapToSource(current)
        frame = self.model.frame_at(source.row()) if current.isValid() else None
        self.selection_changed.emit(frame)

    def _on_only_errors(self, enabled: bool) -> None:
        self.proxy.set_only_errors(enabled)
        self._sync_state()

    def _on_only_marked(self, enabled: bool) -> None:
        self.proxy.set_only_marked(enabled)
        self._sync_state()

    def _on_hex_mode(self, enabled: bool) -> None:
        self.model.set_show_hex(enabled)

    def _apply_filter(self) -> None:
        self.proxy.set_text(self.search.text())
        self._sync_state()

    def _sync_state(self, *_args) -> None:
        total = self.model.rowCount()
        visible = self.proxy.rowCount()
        self.count_label.setText(f"{total} 帧")
        self.mark_count.setText(f"人工标记 {self.model.marked_count}")
        self.prev_mark_btn.setEnabled(self.model.marked_count > 0)
        self.next_mark_btn.setEnabled(self.model.marked_count > 0)
        self.count_label.setToolTip(
            f"当前显示 {visible} / {total} 帧" if visible != total else "已接收帧数"
        )
        self._sync_empty()

    def _sync_empty(self) -> None:
        has_rows = self.proxy.rowCount() > 0
        self.empty.setVisible(not has_rows)
        if not has_rows:
            if self.model.rowCount() > 0:
                self.empty.setText("没有匹配的帧 · 检查搜索词和筛选条件")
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
            self.import_btn.setText("")
            self.import_btn.setFixedWidth(34)
        else:
            self.pause_btn.setText("继续" if self.pause_btn.isChecked() else "暂停")
            self.clear_btn.setText("清空")
            self.import_btn.setText("导入 CSV")
            self.export_btn.setText("导出 CSV")
            for button in (self.pause_btn, self.clear_btn, self.import_btn, self.export_btn):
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
