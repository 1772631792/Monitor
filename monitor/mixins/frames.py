"""报文展示逻辑：批量入表、暂停缓冲、状态统计。"""

from __future__ import annotations

from collections import deque


def _bytes_rate_text(rate: float) -> str:
    if rate >= 1024 * 1024:
        return f"{rate / (1024 * 1024):.1f} MB/s"
    if rate >= 1024:
        return f"{rate / 1024:.1f} KB/s"
    return f"{rate:.0f} B/s"


def _bytes_size_text(total: int) -> str:
    if total >= 1024 * 1024:
        return f"{total / (1024 * 1024):.1f} MB"
    if total >= 1024:
        return f"{total / 1024:.1f} KB"
    return f"{total} B"


class FramesMixin:
    def _init_frames(self) -> None:
        self._paused = False
        self._paused_frames: deque = deque(maxlen=5000)

        self.engine.frames_ready.connect(self._on_frames)
        self.engine.frames_updated.connect(self._on_frames_updated)
        self.engine.metrics_ready.connect(self._on_metrics)
        self.engine.groups_ready.connect(self.period_panel.refresh)
        self.period_panel.address_changed.connect(self.frame_panel.set_address_filter)
        self.period_panel.group_activated.connect(self.frame_panel.show_group)
        self.protocol_combo.currentIndexChanged.connect(
            lambda _index: self.period_panel.set_protocol(self.protocol_combo.currentData() or "auto")
        )
        self.period_panel.set_protocol(self.protocol_combo.currentData() or "auto")
        self.frame_panel.set_protocol(self.protocol_combo.currentData() or "auto")
        self.protocol_combo.currentIndexChanged.connect(
            lambda _index: self.frame_panel.set_protocol(
                self.protocol_combo.currentData() or "auto"
            )
        )
        self.engine.cleared.connect(self._on_cleared)

        self.frame_panel.selection_changed.connect(self.detail_panel.show_frame)
        self.frame_panel.pause_toggled.connect(self._on_pause)
        self.frame_panel.clear_requested.connect(self._clear_frames)
        self.frame_panel.export_requested.connect(self._export_csv)

    def _on_frames(self, frames: list) -> None:
        if not frames:
            return
        if self._paused:
            self._paused_frames.extend(frames)
            return
        self.frame_panel.append_frames(frames)

    def _on_frames_updated(self, frames: list) -> None:
        if not frames or self._paused:
            return
        self.frame_panel.update_many(frames)
        selected = self.frame_panel.current_frame()
        if selected is not None and any(item.index == selected.index for item in frames):
            self.detail_panel.show_frame(selected)

    def _on_metrics(self, metrics: dict) -> None:
        self.chip_total.setText(f"帧 {metrics.get('total', 0)}")
        errors = metrics.get("errors", 0)
        timeouts = metrics.get("timeouts", 0)
        self.chip_errors.setText(f"错误 {errors}")
        self.chip_errors.set_tone("err" if errors else "")
        self.chip_timeouts.setText(f"超时 {timeouts}")
        self.chip_timeouts.set_tone("warn" if timeouts else "")
        rate = metrics.get("rate", 0.0)
        self.chip_rate.setText(f"{rate:.0f} 帧/秒")
        self.chip_rate.set_tone("ok" if rate else "")
        ui_ms = metrics.get("ui_ms", 0.0)
        self.chip_rate.setToolTip(
            f"界面刷新耗时 {ui_ms:.1f} ms（低于 16 ms 可保持 60 帧）"
        )

        bytes_rate = metrics.get("bytes_rate", 0.0)
        self.chip_bytes.setText(_bytes_rate_text(bytes_rate))
        self.chip_bytes.set_tone("ok" if bytes_rate else "")
        total_bytes = metrics.get("total_bytes", 0)
        self.chip_bytes.setToolTip(f"本次已接收 {_bytes_size_text(total_bytes)}")

        if self._paused:
            self.status_hint.setText(
                f"已暂停显示 · 后台仍在收 · 缓冲 {len(self._paused_frames)} 帧 · 空格继续"
            )
        else:
            self.status_hint.setText(
                f"{metrics.get('groups', 0)} 组 · 缓冲 {metrics.get('buffered', 0)} B"
            )

    def _on_pause(self, paused: bool) -> None:
        self._paused = paused
        self.frame_panel.set_paused(paused)
        if paused:
            self.status_hint.setText("已暂停显示 · 后台仍在收 · 空格继续")
        else:
            if self._paused_frames:
                pending = list(self._paused_frames)
                self._paused_frames.clear()
                self.frame_panel.append_frames(pending)
                self.frame_panel.select_latest()
            self.status_hint.setText("已继续显示")

    def _clear_frames(self) -> None:
        self.engine.reset()

    def _on_cleared(self) -> None:
        self._paused_frames.clear()
        self.frame_panel.clear()
        self.period_panel.clear()
        self.detail_panel.show_frame(None)
        self.chip_total.setText("帧 0")
        self.chip_errors.setText("错误 0")
        self.chip_errors.set_tone("")
        self.chip_timeouts.setText("超时 0")
        self.chip_timeouts.set_tone("")
        self.chip_rate.setText("0 帧/秒")
        self.chip_rate.set_tone("")
        self.chip_bytes.setText("0 KB/s")
        self.chip_bytes.set_tone("")
