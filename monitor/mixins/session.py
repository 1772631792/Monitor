"""会话操作：CSV 导入导出与设置持久化。"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..csv_io import export_csv, load_csv
from ..analysis import group_rows_from_frames
from ..settings import app_settings
from ..shortcuts import DEFAULT_SHORTCUTS


class SessionMixin:
    def _init_session(self) -> None:
        self.settings = app_settings()

        self.frame_panel.import_requested.connect(self._import_csv)
        self.engine.error.connect(self._on_engine_error)

    def _on_engine_error(self, message: str) -> None:
        self.set_status(message, error=True)

    # ---------------------------------------------------------- 导出
    def _import_csv(self) -> None:
        if self._source is not None or self._reconnect_timer.isActive():
            self.set_status("请先停止监视，再导入 CSV", error=True)
            return
        path, _filter = QFileDialog.getOpenFileName(
            self, "导入帧 CSV", str(Path.cwd()), "CSV (*.csv);;所有文件 (*)"
        )
        if not path:
            return
        try:
            if Path(path).stat().st_size > 64 * 1024 * 1024:
                QMessageBox.warning(
                    self,
                    "文件过大",
                    "CSV 超过 64 MB，导入会让界面长时间无响应。\n"
                    "请先在 Excel / 脚本里裁剪到需要分析的片段。",
                )
                return
            frames = load_csv(path)
        except (OSError, UnicodeError, ValueError, MemoryError) as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        if not frames:
            self.set_status("CSV 里没有可导入的帧", error=True)
            return
        self.engine.reset()
        self.frame_panel.load_frames(frames)
        self.period_panel.set_protocol("auto")
        self.period_panel.refresh(group_rows_from_frames(frames))
        index = self.source_combo.findData("csv")
        if index >= 0:
            self.source_combo.setCurrentIndex(index)
        self.csv_label.setText(Path(path).name)
        self.csv_label.setToolTip(path)
        self.status_pill.set_online(False, "CSV 离线")
        self.set_status(
            f"已导入 {len(frames)} 帧 · 人工标记 {self.frame_panel.model.marked_count} · {Path(path).name}"
        )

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
            source_key = settings.value("source_key", "", type=str)
            if source_key:
                source = self.source_combo.findData(source_key)
            else:
                old_index = settings.value("source", 0, type=int)
                source = self.source_combo.findData("csv") if old_index == 4 else old_index
                if old_index == 3:
                    source = 0  # 旧版第 4 项是已移除的轨迹重放
            self.source_combo.setCurrentIndex(max(0, min(source, self.source_combo.count() - 1)))
            port = settings.value("port", "", type=str)
            self._preferred_port = port
            if port:
                index = self.port_combo.findText(port)
                if index >= 0:
                    self.port_combo.setCurrentIndex(index)
            baud = settings.value("baud", 115200, type=int)
            index = self.baud_combo.findText(str(baud))
            if index >= 0:
                self.baud_combo.setCurrentIndex(index)
            else:
                self.baud_combo.setCurrentText(str(baud))
            protocol = settings.value("protocol", "auto", type=str)
            index = self.protocol_combo.findData(protocol)
            if index >= 0:
                self.protocol_combo.setCurrentIndex(index)
            self.frame_panel.hex_mode.setChecked(
                settings.value("hex_mode", False, type=bool)
            )
            self._load_transport_prefs(settings)
            self._table_font_size = max(12, min(18, settings.value("table_font_size", 14, type=int)))
            self.frame_panel.set_table_font_size(self._table_font_size)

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
        self.settings.setValue("source_key", self.source_combo.currentData())
        self.settings.setValue("port", self.port_combo.currentText() or self._preferred_port)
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
        self.settings.setValue("table_font_size", self._table_font_size)
        for key, sequence in self._shortcut_keys.items():
            self.settings.setValue(f"shortcut_{key}", sequence)
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("body_sizes", self.body_splitter.sizes())
        self.settings.setValue("left_sizes", self.left_splitter.sizes())
