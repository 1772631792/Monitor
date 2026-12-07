"""报文列表的表格模型与过滤代理。"""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor

from .model import ERROR_STATUSES, Frame, fmt_ms
from .theme import Theme

_COLUMNS = [
    ("#", 52),
    ("时间", 118),
    ("周期", 60),
    ("方向", 52),
    ("地址", 52),
    ("功能", 68),
    ("摘要", 0),
    ("配对", 82),
    ("状态", 76),
]

_MONO_COLUMNS = {0, 1, 2, 4, 5}

MAX_ROWS = 30000
TRIM_ROWS = 8000
COLUMN_SPECS = _COLUMNS


class FrameTableModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.frames: list[Frame] = []
        self._rows: dict[int, int] = {}
        self.show_hex = False
        self.font_size = 14
        self.marked_count = 0
        self.trim_enabled = True

    # ---------------------------------------------------------- Qt 接口
    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.frames)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(_COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):  # noqa: N802
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            if section == 6 and self.show_hex:
                return "HEX"
            return _COLUMNS[section][0]
        return None

    def set_show_hex(self, enabled: bool) -> None:
        """摘要列在“解码摘要”和“原始 HEX”之间切换。"""

        enabled = bool(enabled)
        if enabled == self.show_hex:
            return
        self.show_hex = enabled
        self.headerDataChanged.emit(Qt.Orientation.Horizontal, 6, 6)
        if self.frames:
            self.dataChanged.emit(self.index(0, 6), self.index(len(self.frames) - 1, 6))

    def data(self, index: QModelIndex, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        frame = self.frames[index.row()]
        column = index.column()

        if role == Qt.DisplayRole:
            return self._display(frame, column)
        if role == Qt.TextAlignmentRole:
            if column in (3, 8):
                return int(Qt.AlignCenter)
            if column in (0, 2, 4, 5):
                return int(Qt.AlignRight | Qt.AlignVCenter)
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        if role == Qt.ForegroundRole:
            if column == 0 and frame.marked:
                return QColor("#A97016" if not Theme.dark else "#E8A94E")
            if column == 8:
                return QColor(Theme.status_color(frame.status))
            if column == 3:
                if frame.direction == "TX":
                    return QColor("#0A88B8" if not Theme.dark else "#4FBFE8")
                return QColor(Theme.role_color(frame.role))
            if column == 2 and frame.period_ms is None:
                return QColor(Theme.status_color("OK"))
            return None
        if role == Qt.FontRole:
            return Theme.mono(self.font_size) if column in _MONO_COLUMNS else Theme.font(self.font_size)
        if role == Qt.BackgroundRole:
            if frame.marked:
                return QColor("#FFF5D9" if not Theme.dark else "#3A3020")
            if frame.status in ERROR_STATUSES or frame.status == "EXC":
                if Theme.dark:
                    return QColor("#2A1A1D" if frame.status != "EXC" else "#2B2416")
                return QColor("#FFF8F8" if frame.status != "EXC" else "#FFFCF4")
            return None
        if role == Qt.ToolTipRole:
            return self._tooltip(frame)
        if role == Qt.UserRole:
            return frame
        return None

    # ---------------------------------------------------------- 数据维护
    def set_font_size(self, size: int) -> None:
        self.font_size = max(12, min(18, int(size)))
        if self.frames:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.frames) - 1, len(_COLUMNS) - 1), [Qt.FontRole])

    def append_many(self, frames: list[Frame]) -> None:
        if not frames:
            return
        self._trim_before_insert(len(frames))
        start = len(self.frames)
        self.beginInsertRows(QModelIndex(), start, start + len(frames) - 1)
        for frame in frames:
            self._rows[frame.index] = len(self.frames)
            self.frames.append(frame)
            self.marked_count += int(frame.marked)
        self.endInsertRows()

    def set_mark(self, frame: Frame, marked: bool, note: str = "") -> None:
        row = self._rows.get(frame.index)
        if row is None:
            return
        if frame.marked != marked:
            self.marked_count += 1 if marked else -1
        frame.marked = marked
        frame.mark_note = note if marked else ""
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(_COLUMNS) - 1))

    def update_frame(self, frame: Frame) -> None:
        self.update_many([frame])

    def update_many(self, frames: list[Frame]) -> None:
        """合并相邻行的刷新，避免高速时报文每帧一次 dataChanged。"""

        if not frames:
            return
        rows = sorted({
            row for frame in frames
            if (row := self._rows.get(frame.index)) is not None
        })
        if not rows:
            return
        start = previous = rows[0]
        left, right = 0, len(_COLUMNS) - 1
        for row in rows[1:]:
            if row == previous + 1:
                previous = row
                continue
            self.dataChanged.emit(self.index(start, left), self.index(previous, right))
            start = previous = row
        self.dataChanged.emit(self.index(start, left), self.index(previous, right))

    def clear(self) -> None:
        self.beginResetModel()
        self.frames.clear()
        self._rows.clear()
        self.marked_count = 0
        self.trim_enabled = True
        self.endResetModel()

    def frame_at(self, row: int) -> Frame | None:
        if 0 <= row < len(self.frames):
            return self.frames[row]
        return None

    def _trim_before_insert(self, incoming: int) -> None:
        if not self.trim_enabled:
            return
        overflow = len(self.frames) + incoming - MAX_ROWS
        if overflow <= 0:
            return
        remove = min(len(self.frames), max(overflow, TRIM_ROWS))
        if remove <= 0:
            return
        self.beginRemoveRows(QModelIndex(), 0, remove - 1)
        self.marked_count -= sum(frame.marked for frame in self.frames[:remove])
        del self.frames[:remove]
        self._rows = {frame.index: row for row, frame in enumerate(self.frames)}
        self.endRemoveRows()

    # ---------------------------------------------------------- 显示文本
    def _display(self, frame: Frame, column: int) -> str:
        if column == 0:
            return f"★ {frame.index}" if frame.marked else str(frame.index)
        if column == 1:
            return frame.time_text
        if column == 2:
            return fmt_ms(frame.period_ms)
        if column == 3:
            return frame.role_text
        if column == 4:
            return f"0x{frame.addr:02X}" if frame.addr is not None else "—"
        if column == 5:
            return f"0x{frame.func:02X}" if frame.func is not None else "—"
        if column == 6:
            return frame.hex_text if self.show_hex else frame.summary
        if column == 7:
            return frame.pair_text or "—"
        if column == 8:
            return frame.status_text
        return ""

    @staticmethod
    def _tooltip(frame: Frame) -> str:
        parts = [
            f"#{frame.index}  {frame.time_text}  {len(frame.raw)} 字节",
            frame.summary,
            f"间隔 {fmt_ms(frame.dt_ms)} ms · 周期 {fmt_ms(frame.period_ms)} ms",
        ]
        if frame.note:
            parts.append(frame.note)
        if frame.marked:
            parts.append(f"人工标记：{frame.mark_note or '问题帧'}")
        parts.append(f"HEX: {frame.short_hex}")
        return "\n".join(parts)


class FrameFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._only_errors = False
        self._only_marked = False
        self._address: int | None = None
        self._group_key: str | None = None
        self.setDynamicSortFilter(True)

    def set_text(self, text: str) -> None:
        text = text.strip().lower()
        if text == self._text:
            return
        self._text = text
        self.invalidateFilter()

    def set_only_errors(self, enabled: bool) -> None:
        if enabled == self._only_errors:
            return
        self._only_errors = enabled
        self.invalidateFilter()

    def set_only_marked(self, enabled: bool) -> None:
        if enabled == self._only_marked:
            return
        self._only_marked = enabled
        self.invalidateFilter()

    def refresh_mark(self) -> None:
        if self._only_marked or self._text:
            self.invalidateFilter()

    def set_address(self, address: int | None) -> None:
        if address != self._address:
            self._address = address
            self.invalidateFilter()

    def set_group(self, key: str | None) -> None:
        if key != self._group_key:
            self._group_key = key
            self.invalidateFilter()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:  # noqa: N802
        model = self.sourceModel()
        if not isinstance(model, FrameTableModel):
            return True
        frame = model.frame_at(source_row)
        if frame is None:
            return False
        if self._address is not None and (frame.protocol != "rtu" or frame.addr != self._address):
            return False
        if self._group_key is not None and frame.group_key != self._group_key:
            return False
        if self._only_errors and not frame.is_error:
            return False
        if self._only_marked and not frame.marked:
            return False
        if not self._text:
            return True
        static = frame.search_cache
        if not static:
            frame.build_search_cache()
            static = frame.search_cache
        dynamic = frame.search_dynamic
        if not dynamic:
            frame.rebuild_dynamic()
            dynamic = frame.search_dynamic
        return self._text in static or self._text in dynamic or self._text in frame.mark_note.lower()
