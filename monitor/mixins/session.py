"""会话操作：录制、回放、导出、清空与设置持久化。"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..recorder import export_csv, load_trace
from ..shortcuts import DEFAULT_SHORTCUTS


class SessionMixin:
    def _init_session(self) -> None:
        self._record_path: str | None = None
        self._recording = False
        self._replay_path: str | None = None
        self._replay_meta: dict = {}
        self._replay_records: list = []
        self.settings = QSettings("Monitor", "PacketMonitor")

        self.record_btn.toggled.connect(self._on_record_toggled)
        self.replay_btn.clicked.connect(lambda: self._choose_replay(True))

    # ---------------------------------------------------------- 录制
    def _on_record_toggled(self, checked: bool) -> None:
        if checked:
            if self._source is None:
                self.record_btn.setChecked(False)
                self.set_status("先开始监视，再录制轨迹", error=True)
                return
            default = f"trace_{time.strftime('%Y%m%d_%H%M%S')}.jsonl"
            path, _filter = QFileDialog.getSaveFileName(
                self, "保存轨迹", str(Path.cwd() / default), "Monitor 轨迹 (*.jsonl);;所有文件 (*)"
            )
            if not path:
                self.record_btn.setChecked(False)
                return
            meta = {
                "app": "Monitor",
                "protocol": self.protocol_combo.currentData(),
                "source": self._source_label(),
            }
            try:
                self.engine.start_recording(path, meta)
            except OSError as exc:
                self.record_btn.setChecked(False)
                self.set_status(f"无法写入轨迹：{exc}", error=True)
                return
            self._record_path = path
            self._recording = True
            self.record_btn.setText("停止录制")
            self.set_status(f"正在录制 · {Path(path).name}")
        else:
            if self._recording:
                self.engine.stop_recording()
                self._recording = False
                self.record_btn.setText("录制")
                self.set_status("录制已停止")

    # ---------------------------------------------------------- 回放
    def _choose_replay(self, autostart: bool = True) -> None:
        path, _filter = QFileDialog.getOpenFileName(
            self, "打开轨迹", str(Path.cwd()), "Monitor 轨迹 (*.jsonl);;所有文件 (*)"
        )
        if not path:
            return
        meta, records = load_trace(path)
        if not records:
            QMessageBox.information(self, "回放", "这个文件里没有可回放的帧。")
            return
        self._replay_path = path
        self._replay_meta = meta
        self._replay_records = records
        name = Path(path).name
        if len(name) > 18:
            name = name[:16] + "…"
        self.replay_label.setText(f"{name} · {len(records)} 帧")
        self.replay_label.setToolTip(path)
        protocol = meta.get("protocol") if isinstance(meta, dict) else None
        if protocol:
            index = self.protocol_combo.findData(protocol)
            if index >= 0:
                self.protocol_combo.setCurrentIndex(index)
        if autostart:
            index = self.source_combo.findData("replay")
            if index >= 0:
                self.source_combo.setCurrentIndex(index)
            if self._source is not None:
                self._stop_source()
            self._start_source()

    # ---------------------------------------------------------- 导出
    def _export_csv(self) -> None:
        frames = self.frame_panel.model.frames
        if not frames:
            self.set_status("当前没有可导出的帧", error=True)
            return
        default = f"frames_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        path, _filter = QFileDialog.getSaveFileName(
            self, "导出 CSV", str(Path.cwd() / default), "CSV (*.csv);;所有文件 (*)"
        )
        if not path:
            return
        try:
            export_csv(path, frames)
        except OSError as exc:
            self.set_status(f"导出失败：{exc}", error=True)
            return
        self.set_status(f"已导出 {len(frames)} 帧 · {Path(path).name}")

    # ---------------------------------------------------------- 设置
    def _load_settings(self) -> None:
        settings = self.settings
        self._restoring_settings = True
        try:
            source = settings.value("source", 0, type=int)
            self.source_combo.setCurrentIndex(max(0, min(source, self.source_combo.count() - 1)))
            port = settings.value("port", "", type=str)
            if port:
                index = self.port_combo.findText(port)
                if index >= 0:
                    self.port_combo.setCurrentIndex(index)
            baud = settings.value("baud", 115200, type=int)
            index = self.baud_combo.findText(str(baud))
            if index >= 0:
                self.baud_combo.setCurrentIndex(index)
            protocol = settings.value("protocol", "auto", type=str)
            index = self.protocol_combo.findData(protocol)
            if index >= 0:
                self.protocol_combo.setCurrentIndex(index)
            self.frame_panel.hex_mode.setChecked(
                settings.value("hex_mode", False, type=bool)
            )
            self._load_transport_prefs(settings)

            for key, splitter in (
                ("body_sizes", self.body_splitter),
                ("left_sizes", self.left_splitter),
            ):
                sizes = settings.value(key)
                if sizes:
                    try:
                        splitter.setSizes([int(value) for value in sizes])
                    except (TypeError, ValueError):
                        pass
        finally:
            self._restoring_settings = False

    def _load_transport_prefs(self, settings: QSettings) -> None:
        bytesize = settings.value("serial_bytesize", 8, type=int)
        self._serial_bytesize = bytesize if bytesize in (5, 6, 7, 8) else 8
        parity = settings.value("serial_parity", "None", type=str)
        self._serial_parity = (
            parity if parity in ("None", "Even", "Odd", "Mark", "Space") else "None"
        )
        try:
            stopbits = float(settings.value("serial_stopbits", "1"))
        except (TypeError, ValueError):
            stopbits = 1.0
        self._serial_stopbits = stopbits if stopbits in (1.0, 1.5, 2.0) else 1.0
        flow = settings.value("serial_flow", "None", type=str)
        self._serial_flow = (
            flow if flow in ("None", "Hardware", "Software") else "None"
        )

        self._hex_font_size = max(
            12, min(22, settings.value("hex_font_size", 14, type=int))
        )
        self.detail_panel.set_hex_font_size(self._hex_font_size)

        keys = getattr(self, "_shortcut_keys", {})
        for key, default in DEFAULT_SHORTCUTS.items():
            keys[key] = settings.value(f"shortcut_{key}", default, type=str)
        self._shortcut_keys = keys

    def _save_settings(self) -> None:
        self.settings.setValue("source", self.source_combo.currentIndex())
        self.settings.setValue("port", self.port_combo.currentText())
        try:
            self.settings.setValue("baud", int(self.baud_combo.currentText()))
        except ValueError:
            pass
        self.settings.setValue("protocol", self.protocol_combo.currentData())
        self.settings.setValue("hex_mode", self.frame_panel.hex_mode.isChecked())
        self.settings.setValue("theme", "dark" if self.dark else "light")
        self.settings.setValue("serial_bytesize", self._serial_bytesize)
        self.settings.setValue("serial_parity", self._serial_parity)
        self.settings.setValue("serial_stopbits", f"{self._serial_stopbits:g}")
        self.settings.setValue("serial_flow", self._serial_flow)
        self.settings.setValue("hex_font_size", self._hex_font_size)
        for key, sequence in self._shortcut_keys.items():
            self.settings.setValue(f"shortcut_{key}", sequence)
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("body_sizes", self.body_splitter.sizes())
        self.settings.setValue("left_sizes", self.left_splitter.sizes())
