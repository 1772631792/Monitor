"""数据源生命周期与发送逻辑：串口 / TCP / 模拟。"""

from __future__ import annotations

import re

from PySide6.QtCore import QTimer, Qt

from ..protocol import append_crc
from ..serial_worker import SerialTransport, list_ports_sorted
from ..sim import SimSource
from ..transport import TcpClientTransport


class TransportMixin:
    def _init_transport(self) -> None:
        self._source = None
        self._running = False
        self._restoring_settings = False
        self._user_stopped = False
        self._reconnect_attempts = 0
        self._reconnect_key = ""
        self._preferred_port = ""
        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setSingleShot(True)
        self._reconnect_timer.timeout.connect(self._attempt_reconnect)
        self._param_widgets = [
            self.source_combo,
            self.port_combo,
            self.refresh_btn,
            self.baud_combo,
            self.host_edit,
            self.tcp_port_spin,
            self.protocol_combo,
        ]

        self.source_combo.currentIndexChanged.connect(self._on_source_changed)
        self.protocol_combo.currentIndexChanged.connect(self._update_send_state)
        self.connect_btn.clicked.connect(self._toggle_connection)
        self.send_btn.clicked.connect(self._send_frame)
        self.send_edit.returnPressed.connect(self._send_frame)
        self.refresh_btn.clicked.connect(self.refresh_ports)
        self.port_combo.activated.connect(
            lambda _index: setattr(self, "_preferred_port", self.port_combo.currentText())
        )

        self.port_timer = QTimer(self)
        self.port_timer.setInterval(2000)
        self.port_timer.timeout.connect(self._auto_refresh_ports)
        self.port_timer.start()

        self._on_source_changed(self.source_combo.currentIndex())

    # ---------------------------------------------------------- 界面状态
    def _on_source_changed(self, index: int) -> None:
        if 0 <= index < self.param_stack.count():
            self.param_stack.setCurrentIndex(index)
        key = self.source_combo.itemData(index)
        if not self._running and self._reconnect_timer.isActive():
            self._reconnect_timer.stop()
            self._reconnect_attempts = 0
        if hasattr(self, "send_row"):
            self.send_row.setVisible(key in ("serial", "tcp"))
        if hasattr(self, "_update_compact_chrome"):
            self._update_compact_chrome()
        self._update_send_state()
        if not self._running:
            self.connect_btn.setText("开始监视")
            self.connect_btn.setEnabled(key != "csv")
            self.status_pill.set_online(False, "CSV 离线" if key == "csv" else "未连接")
            self.set_status(self._source_hint(index))
        if key == "serial" and not self._restoring_settings:
            self.refresh_ports()

    def _source_hint(self, index: int) -> str:
        key = self.source_combo.itemData(index)
        return {
            "serial": "串口列表每 2 秒自动刷新，插好 USB 后直接选端口；只监听不影响总线。",
            "tcp": "连接到 TCP 服务端，断线后自动重连。",
            "sim": "模拟模式：按当前协议生成 Modbus / CompoWay/F / FINS / CAN 流量，可直接看频率。",
            "csv": "已导出的 CSV 用报文表上的“导入 CSV”打开；可继续编辑标记并再次导出。",
        }.get(key, "就绪")

    def _set_running(self, running: bool) -> None:
        self._running = running
        if hasattr(self, "_update_compact_chrome"):
            self._update_compact_chrome()
        self.connect_btn.setText("停止监视" if running else "开始监视")
        self.connect_btn.setProperty("running", "true" if running else "false")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        for widget in self._param_widgets:
            widget.setEnabled(not running)
        self.connect_btn.setEnabled(self.source_combo.currentData() != "csv")
        self.frame_panel.import_btn.setEnabled(not running)
        self._update_send_state()
        if not running:
            self.status_pill.set_online(False, "已停止")

    def _update_send_state(self) -> None:
        key = self.source_combo.currentData()
        supports = key in ("serial", "tcp")
        enabled = supports and self._running
        self.send_edit.setEnabled(enabled)
        self.send_btn.setEnabled(enabled)
        self.auto_crc.setEnabled(enabled and self.protocol_combo.currentData() in ("auto", "modbus_rtu"))

    # ---------------------------------------------------------- 连接
    def _toggle_connection(self) -> None:
        if self._source is not None:
            self._stop_source(manual=True)
        else:
            self._user_stopped = False
            self._reconnect_timer.stop()
            self._reconnect_attempts = 0
            self._start_source()

    def _start_source(self) -> None:
        if self._source is not None:
            return
        self._user_stopped = False
        self._reconnect_timer.stop()
        key = self.source_combo.currentData()
        protocol = self.protocol_combo.currentData() or "auto"

        source = None
        if key == "serial":
            port = self.port_combo.currentText().strip()
            if not port:
                self.set_status("未发现可用串口，插好 USB 线后点刷新", error=True)
                return
            try:
                baud = int(self.baud_combo.currentText())
            except ValueError:
                baud = 0
            if not 300 <= baud <= 3000000:
                self.set_status("波特率请输入 300 到 3000000 之间的整数", error=True)
                return
            source = SerialTransport(
                port,
                baud,
                bytesize=self._serial_bytesize,
                parity=self._serial_parity,
                stopbits=self._serial_stopbits,
                flow=self._serial_flow,
            )
            self.engine.set_baud(baud)
        elif key == "tcp":
            host = self.host_edit.text().strip() or "127.0.0.1"
            port = int(self.tcp_port_spin.value())
            source = TcpClientTransport(host, port)
            self.engine.set_bytes_per_sec(0.0)
        elif key == "sim":
            source = SimSource(protocol=protocol)
            self.engine.set_bytes_per_sec(0.0)
        elif key == "csv":
            self.set_status("CSV 已导入表格；要抓新报文，请切换到串口或 TCP")
            return
        if source is None:
            return

        reconnecting = self._reconnect_attempts > 0 and key in ("serial", "tcp")
        if reconnecting:
            self.engine.framer.reset()
        else:
            self.engine.reset()
        if self._paused:
            self.frame_panel.set_paused(False)
            self._on_pause(False)
        if not reconnecting:
            self.engine.set_protocol(protocol)

        source.error_occurred.connect(self._on_source_error)
        source.connected.connect(self._on_connected)
        source.disconnected.connect(self._on_disconnected)

        self._source = source
        self.engine.attach_source(source)
        self._set_running(True)
        self.status_pill.set_online(False, "连接中…")
        self.set_status(f"正在打开 · {self._source_label()}")
        source.start()

    def _stop_source(self, manual: bool = False) -> None:
        if manual:
            self._user_stopped = True
            self._reconnect_timer.stop()
            self._reconnect_attempts = 0
        source = self._source
        self._source = None
        if source is not None:
            try:
                source.stop()
            except Exception:
                pass
            try:
                source.deleteLater()
            except Exception:
                pass
        self.engine.detach_source()
        self._set_running(False)
        self.set_status("已停止监视")

    def _on_connected(self) -> None:
        if self._source is None or self.sender() is not self._source:
            return
        self._reconnect_timer.stop()
        self._reconnect_attempts = 0
        self._user_stopped = False
        self.status_pill.set_online(True, "已连接")
        self.set_status(f"监视中 · {self._source_label()}")
        source = self._source
        bytes_seen = self.engine._total_bytes
        QTimer.singleShot(5000, lambda: self._warn_if_silent(source, bytes_seen))
        self._update_send_state()

    def _warn_if_silent(self, source, bytes_seen: int) -> None:
        if source is not self._source or self.engine._total_bytes > bytes_seen:
            return
        if self.source_combo.currentData() == "serial":
            self.set_status("已连接但未收到数据 · 检查接线、串口参数和总线是否有通信", error=True)
        elif self.source_combo.currentData() == "tcp":
            self.set_status("已连接但未收到数据 · 检查远端是否正在发送", error=True)

    def _on_disconnected(self) -> None:
        if self._source is None or self.sender() is not self._source:
            return
        self._stop_source()
        self._schedule_reconnect("连接已断开")

    def _on_source_error(self, message: str) -> None:
        if self.sender() is not None and self.sender() is not self._source:
            return
        had_source = self._source is not None
        if had_source:
            self._stop_source()
        reason = message or "数据源异常"
        if not self._schedule_reconnect(reason):
            self.set_status(reason, error=True)

    def _schedule_reconnect(self, reason: str) -> bool:
        """掉线后按 0.8s 起的退避节奏重试，最多 5 次；手动停止即取消。"""

        key = self.source_combo.currentData()
        if key not in ("serial", "tcp"):
            return False
        if self._user_stopped or self._source is not None:
            return False
        if self._reconnect_attempts >= 5:
            self.set_status(f"{reason} · 已停止自动重连，点“开始监视”重试", error=True)
            return False
        self._reconnect_attempts += 1
        delay = min(5.0, 0.8 * self._reconnect_attempts)
        self._reconnect_key = key
        brief = reason.splitlines()[0].split("：", 1)[0].strip()
        if len(brief) > 36:
            brief = brief[:34] + "…"
        self.status_label.setToolTip(reason)
        self.set_status(
            f"{brief} · {delay:.1f}s 后自动重连（{self._reconnect_attempts}/5）",
            error=True,
        )
        self._reconnect_timer.start(int(delay * 1000))
        return True

    def _attempt_reconnect(self) -> None:
        if self._user_stopped or self._source is not None:
            return
        if self.source_combo.currentData() != self._reconnect_key:
            self._reconnect_attempts = 0
            return
        self.set_status(f"正在重连 · {self._source_label()}")
        self._start_source()
        if self._source is None:
            self._schedule_reconnect("重连失败")

    def _source_label(self) -> str:
        key = self.source_combo.currentData()
        if key == "serial":
            return (
                f"{self.port_combo.currentText()} "
                f"{self.baud_combo.currentText()} {self._serial_frame_text()}"
            )
        if key == "tcp":
            return f"TCP {self.host_edit.text().strip() or '127.0.0.1'}:{self.tcp_port_spin.value()}"
        if key == "sim":
            name = {
                "compoway": "CompoWay/F",
                "fins": "FINS/TCP",
                "can": "CAN (SLCAN)",
            }.get(self.protocol_combo.currentData(), "Modbus RTU")
            return f"模拟模式 · {name}"
        return ""

    def _serial_frame_text(self) -> str:
        parity = {
            "None": "N",
            "Even": "E",
            "Odd": "O",
            "Mark": "M",
            "Space": "S",
        }.get(self._serial_parity, "N")
        stop = {1: "1", 1.5: "1.5", 2: "2"}.get(self._serial_stopbits, "1")
        text = f"{self._serial_bytesize}{parity}{stop}"
        if self._serial_flow == "Hardware":
            text += " RTS/CTS"
        elif self._serial_flow == "Software":
            text += " XON/XOFF"
        return text

    # ---------------------------------------------------------- 串口列表
    def refresh_ports(self) -> None:
        ports = list_ports_sorted()
        current = self.port_combo.currentText()
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        for port in ports:
            self.port_combo.addItem(port.device)
            self.port_combo.setItemData(
                self.port_combo.count() - 1,
                f"{port.device} · {port.description or '未知设备'}",
                Qt.ItemDataRole.ToolTipRole,
            )
        available = [port.device for port in ports]
        if current in available:
            self.port_combo.setCurrentText(current)
        elif self._preferred_port in available:
            self.port_combo.setCurrentText(self._preferred_port)
        elif ports:
            self.port_combo.setCurrentIndex(0)
        self.port_combo.blockSignals(False)
        if ports:
            self.port_combo.setToolTip(f"{len(ports)} 个串口 · 每 2 秒自动刷新")
        else:
            self.port_combo.setToolTip(
                "未发现串口 · 每 2 秒自动刷新，插好 USB 后会自动出现"
            )

    def _auto_refresh_ports(self) -> None:
        if self._running or self.port_combo.view().isVisible():
            return
        self.refresh_ports()

    # ---------------------------------------------------------- 发送
    def _send_frame(self) -> None:
        if self._source is None:
            self.set_status("先开始监视，再发送", error=True)
            return
        text = self.send_edit.text()
        compact = re.sub(r"[^0-9a-fA-F]", "", text)
        if not compact or len(compact) % 2 != 0 or not re.fullmatch(r"[0-9a-fA-F\s,;:-]+", text):
            self.set_status("HEX 输入不完整：请输入偶数个十六进制字符", error=True)
            return
        data = bytes.fromhex(compact)
        if self.auto_crc.isChecked() and self.protocol_combo.currentData() in ("auto", "modbus_rtu"):
            data = append_crc(data)
        if self.engine.send(data):
            self.set_status(f"已发送 {len(data)} 字节")
