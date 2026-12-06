"""主窗口：顶栏、连接条、报文流 + 周期 + 详情、状态栏。"""

from __future__ import annotations

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .engine import MonitorEngine
from .icons import app_icon, icon
from .mixins.frames import FramesMixin
from .mixins.session import SessionMixin
from .mixins.transport import TransportMixin
from .protocol import FRAMERS
from .shortcuts import DEFAULT_SHORTCUTS
from .theme import Theme, style_sheet
from .ui.detail_panel import DetailPanel
from .ui.frame_panel import FramePanel
from .ui.period_panel import PeriodPanel
from .widgets import Chip, StatusPill, field_label, hint_label, muted_label

BAUDS = ["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"]

PROTOCOL_SHORT = {
    "auto": "自动识别",
    "modbus_rtu": "RTU",
    "modbus_ascii": "ASCII",
    "modbus_tcp": "TCP",
    "aibus": "AIBus",
    "text": "文本行",
    "raw": "原始字节",
}

PROTOCOL_TIPS = {
    "auto": "自动识别 Modbus RTU / ASCII / TCP",
    "modbus_rtu": "Modbus RTU",
    "modbus_ascii": "Modbus ASCII",
    "modbus_tcp": "Modbus TCP",
    "aibus": "宇电 AIBus",
    "text": "文本行",
    "raw": "原始字节 / HEX",
}

SOURCE_TIPS = {
    "serial": "串口",
    "tcp": "TCP 客户端",
    "sim": "模拟模式",
    "replay": "回放录制轨迹",
}

SPACE = QKeySequence(Qt.Key.Key_Space)


def _pause_uses_space(sequence: str) -> bool:
    """暂停快捷键留空或就是空格时，无需再额外绑定空格。"""
    if not sequence:
        return True
    return QKeySequence(sequence) == SPACE


def _wants_space(widget: QWidget | None) -> bool:
    """焦点在可输入控件里时，空格应作为字符输入，不能触发暂停。"""
    while widget is not None:
        if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
            return True
        if isinstance(widget, QComboBox) and widget.isEditable():
            return True
        widget = widget.parentWidget()
    return False


class MainWindow(QMainWindow, FramesMixin, SessionMixin, TransportMixin):
    def __init__(self) -> None:
        super().__init__()
        self.dark = False
        self.setWindowTitle("NekoScope · 通用报文监视器")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1000, 600)
        self.resize(1420, 880)

        self._shortcut_keys = dict(DEFAULT_SHORTCUTS)
        self._shortcuts: dict[str, QShortcut] = {}
        self._serial_bytesize = 8
        self._serial_parity = "None"
        self._serial_stopbits = 1.0
        self._serial_flow = "None"
        self._hex_font_size = 14

        # 先套用样式再建控件：避免 Fusion 首次布局下拉框时的长时间初始化。
        self.settings = QSettings("Monitor", "PacketMonitor")
        initial_dark = self.settings.value("theme", "light", type=str) == "dark"
        Theme.set_dark(initial_dark)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(style_sheet(initial_dark))
            app.setFont(Theme.font(13))

        self.engine = MonitorEngine(self)
        self._build_ui()
        self._init_frames()
        self._init_session()
        self._init_transport()

        self._load_settings()
        dark = self.settings.value("theme", "light", type=str) == "dark"
        self._apply_theme(dark)
        geometry = self.settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        else:
            self._center_on_screen()

        self._install_shortcuts()
        self._install_space_pause()
        self.set_status(self._source_hint(self.source_combo.currentIndex()))

    # ---------------------------------------------------------- 布局
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        outer = QVBoxLayout(root)
        outer.setContentsMargins(16, 14, 16, 10)
        outer.setSpacing(10)

        outer.addWidget(self._build_topbar())

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setHandleWidth(10)
        body.setChildrenCollapsible(False)
        self.frame_panel = FramePanel()
        self.period_panel = PeriodPanel()
        self.detail_panel = DetailPanel()
        self.detail_panel.setMinimumWidth(300)

        left = QSplitter(Qt.Orientation.Vertical)
        left.setHandleWidth(10)
        left.setChildrenCollapsible(False)
        left.addWidget(self.frame_panel)
        left.addWidget(self.period_panel)
        left.setSizes([400, 200])
        left.setStretchFactor(0, 11)
        left.setStretchFactor(1, 5)

        body.addWidget(left)
        body.addWidget(self.detail_panel)
        body.setSizes([930, 420])
        body.setStretchFactor(0, 5)
        body.setStretchFactor(1, 2)
        outer.addWidget(body, 1)
        self.body_splitter = body
        self.left_splitter = left

        outer.addLayout(self._build_status())

    def _build_topbar(self) -> QFrame:
        """顶部命令条：品牌 + 数据源/串口参数 + 协议 + 操作 + 状态/主题。"""

        bar = QFrame()
        bar.setObjectName("topBar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(14, 7, 14, 7)
        outer.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(7)

        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(28, 28))
        logo.setFixedSize(30, 30)
        row.addWidget(logo)

        title = QLabel("NekoScope")
        title.setObjectName("brand")
        title.setToolTip("通用报文监视 · 帧级时序与发送频率")
        row.addWidget(title)
        self.brand_label = title

        sep = QFrame()
        sep.setObjectName("sep")
        sep.setFixedSize(1, 22)
        row.addWidget(sep)
        self.brand_sep = sep

        self.source_label = field_label("数据源")
        row.addWidget(self.source_label)
        self.source_combo = QComboBox()
        self.source_combo.setFixedWidth(104)
        self.source_combo.addItem("串口", "serial")
        self.source_combo.addItem("TCP", "tcp")
        self.source_combo.addItem("模拟", "sim")
        self.source_combo.addItem("回放", "replay")
        for index in range(self.source_combo.count()):
            key = self.source_combo.itemData(index)
            self.source_combo.setItemData(
                index, SOURCE_TIPS.get(key, ""), Qt.ItemDataRole.ToolTipRole
            )
        row.addWidget(self.source_combo)

        self.param_stack = QStackedWidget()
        self.param_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.param_stack.setMaximumWidth(340)
        self._build_param_pages()
        row.addWidget(self.param_stack, 1)

        self.protocol_label = field_label("协议")
        row.addWidget(self.protocol_label)
        self.protocol_combo = QComboBox()
        self.protocol_combo.setFixedWidth(118)
        for key, (label, _cls) in FRAMERS.items():
            self.protocol_combo.addItem(PROTOCOL_SHORT.get(key, label), key)
            self.protocol_combo.setItemData(
                self.protocol_combo.count() - 1,
                PROTOCOL_TIPS.get(key, label),
                Qt.ItemDataRole.ToolTipRole,
            )
        row.addWidget(self.protocol_combo)

        self.connect_btn = QPushButton("开始监视")
        self.connect_btn.setObjectName("connect")
        self.connect_btn.setMinimumWidth(100)
        row.addWidget(self.connect_btn)

        self.record_btn = QPushButton("录制")
        self.record_btn.setObjectName("record")
        self.record_btn.setCheckable(True)
        self.record_btn.setIcon(icon("record", 14))
        self.record_btn.setEnabled(False)
        row.addWidget(self.record_btn)

        self.replay_btn = QPushButton("回放")
        self.replay_btn.setObjectName("quiet")
        self.replay_btn.setIcon(icon("folder", 14))
        row.addWidget(self.replay_btn)

        row.addStretch(1)

        self.status_pill = StatusPill()
        row.addWidget(self.status_pill)

        self.theme_btn = QPushButton("深色")
        self.theme_btn.setObjectName("quiet")
        self.theme_btn.setIcon(icon("moon", 14))
        self.theme_btn.clicked.connect(self._toggle_theme)
        row.addWidget(self.theme_btn)

        self.settings_btn = QToolButton()
        self.settings_btn.setObjectName("iconBtn")
        self.settings_btn.setIcon(icon("settings", 16))
        self.settings_btn.setFixedSize(28, 28)
        self.settings_btn.setToolTip("设置：串口帧参数 / HEX 字号 / 快捷键（Ctrl+,）")
        self.settings_btn.clicked.connect(self._open_settings)
        row.addWidget(self.settings_btn)
        outer.addLayout(row)

        self.send_row = QWidget()
        self.send_row.setObjectName("paramPage")
        send_row = QHBoxLayout(self.send_row)
        send_row.setContentsMargins(0, 0, 0, 0)
        send_row.setSpacing(8)
        send_row.addWidget(field_label("发送"))
        self.send_edit = QLineEdit()
        self.send_edit.setPlaceholderText("HEX，如 01 03 00 00 00 0A（仅串口 / TCP）")
        send_row.addWidget(self.send_edit, 1)
        self.auto_crc = QPushButton("自动 CRC")
        self.auto_crc.setCheckable(True)
        self.auto_crc.setObjectName("quiet")
        send_row.addWidget(self.auto_crc)
        self.send_btn = QPushButton("发送")
        self.send_btn.setIcon(icon("send", 14))
        self.send_btn.setEnabled(False)
        send_row.addWidget(self.send_btn)
        outer.addWidget(self.send_row)
        return bar

    def _build_param_pages(self) -> None:
        serial_page = QWidget()
        serial_page.setObjectName("paramPage")
        serial = QHBoxLayout(serial_page)
        serial.setContentsMargins(0, 0, 0, 0)
        serial.setSpacing(7)
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(132)
        self.port_combo.setPlaceholderText("无串口")
        serial.addWidget(self.port_combo)
        self.refresh_btn = QToolButton()
        self.refresh_btn.setObjectName("iconBtn")
        self.refresh_btn.setIcon(icon("refresh", 15))
        self.refresh_btn.setFixedSize(26, 26)
        self.refresh_btn.setToolTip("立即刷新串口列表；未监视时每 2 秒自动刷新")
        serial.addWidget(self.refresh_btn)
        auto_hint = hint_label("自动刷新")
        auto_hint.setWordWrap(False)
        auto_hint.setToolTip("每 2 秒自动刷新，监视中暂停，停止后继续")
        serial.addWidget(auto_hint)
        self.auto_refresh_hint = auto_hint
        self.baud_combo = QComboBox()
        self.baud_combo.addItems(BAUDS)
        self.baud_combo.setCurrentText("115200")
        self.baud_combo.setFixedWidth(94)
        self.baud_combo.setToolTip("波特率")
        serial.addWidget(self.baud_combo)
        serial.addStretch(1)
        self.param_stack.addWidget(serial_page)

        tcp_page = QWidget()
        tcp_page.setObjectName("paramPage")
        tcp = QHBoxLayout(tcp_page)
        tcp.setContentsMargins(0, 0, 0, 0)
        tcp.setSpacing(6)
        self.host_edit = QLineEdit("127.0.0.1")
        self.host_edit.setFixedWidth(124)
        self.host_edit.setToolTip("作为客户端连接远端 TCP 服务")
        tcp.addWidget(self.host_edit)
        tcp.addWidget(muted_label(":"))
        self.tcp_port_spin = QSpinBox()
        self.tcp_port_spin.setRange(1, 65535)
        self.tcp_port_spin.setValue(502)
        self.tcp_port_spin.setFixedWidth(76)
        tcp.addWidget(self.tcp_port_spin)
        tcp.addStretch(1)
        self.param_stack.addWidget(tcp_page)

        sim_page = QWidget()
        sim_page.setObjectName("paramPage")
        sim = QHBoxLayout(sim_page)
        sim.setContentsMargins(0, 0, 0, 0)
        sim.setSpacing(8)
        sim_hint = hint_label("5Hz / 2Hz / 1Hz + 异常")
        sim_hint.setWordWrap(False)
        sim_hint.setToolTip("01/02 从站轮询；周期性注入异常、CRC 错和丢响应")
        sim.addWidget(sim_hint)
        sim.addStretch(1)
        self.param_stack.addWidget(sim_page)

        replay_page = QWidget()
        replay_page.setObjectName("paramPage")
        replay = QHBoxLayout(replay_page)
        replay.setContentsMargins(0, 0, 0, 0)
        replay.setSpacing(7)
        self.replay_label = hint_label("未选择轨迹")
        self.replay_label.setWordWrap(False)
        self.replay_label.setMinimumWidth(80)
        self.replay_label.setMaximumWidth(140)
        replay.addWidget(self.replay_label)
        replay.addStretch(1)
        self.choose_replay_btn = QPushButton("文件")
        self.choose_replay_btn.setObjectName("quiet")
        self.choose_replay_btn.setIcon(icon("folder", 14))
        replay.addWidget(self.choose_replay_btn)
        self.replay_speed = QComboBox()
        for speed in (0.5, 1.0, 2.0, 4.0):
            self.replay_speed.addItem(f"{speed:g}x", speed)
        self.replay_speed.setCurrentIndex(1)
        self.replay_speed.setFixedWidth(62)
        replay.addWidget(self.replay_speed)
        self.param_stack.addWidget(replay_page)

    def _build_status(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(6, 0, 6, 0)
        row.setSpacing(8)
        self.status_label = muted_label("就绪")
        row.addWidget(self.status_label)
        self.status_hint = hint_label("")
        self.status_hint.setWordWrap(False)
        row.addWidget(self.status_hint)
        row.addStretch(1)

        self.chip_total = Chip("帧 0")
        self.chip_errors = Chip("错误 0")
        self.chip_timeouts = Chip("超时 0")
        self.chip_rate = Chip("0 帧/秒", "ok")
        self.chip_bytes = Chip("0 KB/s")
        for chip in (self.chip_total, self.chip_errors, self.chip_timeouts,
                     self.chip_rate, self.chip_bytes):
            row.addWidget(chip)
        return row

    # ---------------------------------------------------------- 主题
    def _toggle_theme(self) -> None:
        self._apply_theme(not self.dark)

    def _apply_theme(self, dark: bool) -> None:
        self.dark = bool(dark)
        Theme.set_dark(self.dark)
        app = QApplication.instance()
        if app is not None:
            sheet = style_sheet(self.dark)
            if app.styleSheet() != sheet:
                app.setStyleSheet(sheet)
            font = Theme.font(13)
            if app.font() != font:
                app.setFont(font)
        self.theme_btn.setText("明亮" if self.dark else "深色")
        self.theme_btn.setIcon(icon("sun" if self.dark else "moon", 14))
        self.settings_btn.setIcon(
            icon("settings", 16, "#93A2B7" if self.dark else "#7C8CA0")
        )
        for widget in (self.status_pill, self.chip_total, self.chip_errors,
                       self.chip_timeouts, self.chip_rate, self.chip_bytes, self.connect_btn):
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self.frame_panel.table.viewport().update()
        self.period_panel.table.viewport().update()
        self.detail_panel.fields.viewport().update()

    # ---------------------------------------------------------- 状态
    def set_status(self, text: str, error: bool = False) -> None:
        self.status_label.setText(text)
        if not error:
            self.status_label.setToolTip("")
        color = "#FF7E8D" if self.dark else "#CF4456"
        self.status_label.setStyleSheet(f"color:{color};" if error else "")

    # ---------------------------------------------------------- 尺寸 / 快捷键
    def resizeEvent(self, event) -> None:  # noqa: N802
        self._update_compact_chrome()
        super().resizeEvent(event)

    def _update_compact_chrome(self) -> None:
        hint = getattr(self, "auto_refresh_hint", None)
        combo = getattr(self, "source_combo", None)
        if hint is None or combo is None:
            return
        compact = self.width() < 1280
        running = bool(getattr(self, "_running", False))
        hint.setVisible(combo.currentData() == "serial" and not running and not compact)
        for widget in (
            self.brand_label,
            self.brand_sep,
            self.source_label,
            self.protocol_label,
        ):
            widget.setVisible(not compact)
        self.source_combo.setFixedWidth(92 if compact else 104)
        self.protocol_combo.setFixedWidth(104 if compact else 118)
        self.port_combo.setMinimumWidth(100 if compact else 132)
        self.baud_combo.setFixedWidth(90 if compact else 94)
        self.connect_btn.setMinimumWidth(84 if compact else 100)

        # 状态栏：窄屏优先保留帧数 / 错误 / 超时 / 帧率，隐藏字节速率与分组提示
        narrow = self.width() < 1240
        self.status_hint.setVisible(not narrow)
        self.chip_bytes.setVisible(not narrow)

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else None
        if area is None:
            return
        width = min(1420, area.width() - 60)
        height = min(880, area.height() - 50)
        self.resize(width, height)
        self.move(area.x() + (area.width() - width) // 2,
                  area.y() + (area.height() - height) // 2)

    def _install_shortcuts(self) -> None:
        self._apply_shortcuts(self._shortcut_keys)

    def _apply_shortcuts(self, mapping: dict) -> None:
        for shortcut in self._shortcuts.values():
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._shortcuts.clear()
        self._shortcut_keys = dict(mapping)
        for key, sequence in self._shortcut_keys.items():
            slot = self._shortcut_slot(key)
            if slot is None or not sequence:
                continue
            keys = QKeySequence(sequence)
            if keys.isEmpty():
                continue
            shortcut = QShortcut(keys, self)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(slot)
            self._shortcuts[key] = shortcut
        self._sync_space_pause()

    def _install_space_pause(self) -> None:
        # 空格固定用于暂停 / 继续显示：数据照常接收，只冻结报文表刷新。
        self._space_pause = QShortcut(SPACE, self)
        self._space_pause.setContext(Qt.ShortcutContext.WindowShortcut)
        self._space_pause.activated.connect(self.frame_panel.pause_btn.click)
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._sync_space_pause)
        self._sync_space_pause()

    def _sync_space_pause(self, *_args) -> None:
        # 输入框里空格要能正常打字，暂停快捷键设为空格时也不必重复绑定。
        shortcut = getattr(self, "_space_pause", None)
        if shortcut is None:
            return
        blocked = _pause_uses_space(self._shortcut_keys.get("pause", ""))
        shortcut.setEnabled(not blocked and not _wants_space(QApplication.focusWidget()))

    def _shortcut_slot(self, key: str):
        return {
            "start_stop": self._toggle_connection,
            "pause": self.frame_panel.pause_btn.click,
            "clear": self._clear_frames,
            "export": self._export_csv,
            "record": self.record_btn.click,
            "search": self._focus_search,
            "hex_view": self._toggle_hex_view,
            "theme": self._toggle_theme,
            "settings": self._open_settings,
        }.get(key)

    def _toggle_hex_view(self) -> None:
        mode = self.frame_panel.hex_mode
        mode.setChecked(not mode.isChecked())

    def _open_settings(self) -> None:
        from .ui.settings_dialog import SettingsDialog

        dialog = SettingsDialog(
            serial={
                "bytesize": self._serial_bytesize,
                "parity": self._serial_parity,
                "stopbits": self._serial_stopbits,
                "flow": self._serial_flow,
            },
            hex_font_size=self._hex_font_size,
            shortcuts=self._shortcut_keys,
            parent=self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        values = dialog.values()
        serial = values["serial"]
        changed = (
            serial["bytesize"] != self._serial_bytesize
            or serial["parity"] != self._serial_parity
            or serial["stopbits"] != self._serial_stopbits
            or serial["flow"] != self._serial_flow
        )
        self._serial_bytesize = serial["bytesize"]
        self._serial_parity = serial["parity"]
        self._serial_stopbits = serial["stopbits"]
        self._serial_flow = serial["flow"]
        self._hex_font_size = values["hex_font_size"]
        self.detail_panel.set_hex_font_size(self._hex_font_size)
        self._apply_shortcuts(values["shortcuts"])
        self._save_settings()
        if changed and self._source is not None and self.source_combo.currentData() == "serial":
            self.set_status("设置已保存 · 串口帧参数将在下次连接时生效")
        else:
            self.set_status("设置已保存")

    def _focus_search(self) -> None:
        self.frame_panel.search.setFocus()
        self.frame_panel.search.selectAll()

    # ---------------------------------------------------------- 关闭
    def closeEvent(self, event) -> None:  # noqa: N802
        self._user_stopped = True
        self._reconnect_timer.stop()
        self._save_settings()
        if self._source is not None:
            self._stop_source(manual=True)
        self.engine.stop_recording()
        super().closeEvent(event)
