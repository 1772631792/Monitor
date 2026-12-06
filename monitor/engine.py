"""解析引擎：数据源 → 分帧 → 解码 → 时序分析 → 批量送 UI。

UI 线程只做轻量工作，接收线程只负责读；分帧和统计都在主线程完成，
以约 60Hz（16ms）批量刷新。同一批里的“帧更新”会按序号合并后一次发出，
避免高速报文下每帧一个信号把界面拖慢。
"""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QObject, Qt, QTimer, Signal

from .analysis import Analyzer
from .model import Frame
from .protocol import decode_frame, make_framer
from .recorder import TraceRecorder

BATCH_INTERVAL_MS = 16
IDLE_INTERVAL_MS = 20
STATS_INTERVAL_MS = 400
IDLE_GAP_S = 0.020
MAX_BATCH = 4000


class MonitorEngine(QObject):
    frames_ready = Signal(list)
    frames_updated = Signal(list)
    metrics_ready = Signal(dict)
    groups_ready = Signal(list)
    cleared = Signal()
    error = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.framer = make_framer("auto")
        self.analyzer = Analyzer()
        self._source = None
        self._seq = 0
        self._pending: list[Frame] = []
        self._updates: dict[int, Frame] = {}
        self._recorder: TraceRecorder | None = None
        self._bytes_per_sec = 0.0
        self._last_data_ts = 0.0
        self._last_ingest = 0.0
        self._total_bytes = 0
        self._byte_events: deque[tuple[float, int]] = deque()
        self._flush_ms = 0.0
        self._aibus_addrs: set[int] = set()
        self._error_times: deque[float] = deque(maxlen=4)
        self._clock = QElapsedTimer()

        self._ui_timer = QTimer(self)
        self._ui_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._ui_timer.setInterval(BATCH_INTERVAL_MS)
        self._ui_timer.timeout.connect(self._flush_batch)

        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(IDLE_INTERVAL_MS)
        self._idle_timer.timeout.connect(self._check_idle)

        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(STATS_INTERVAL_MS)
        self._stats_timer.timeout.connect(self._emit_stats)

    # ---------------------------------------------------------- 配置
    def set_protocol(self, key: str) -> None:
        self.framer = make_framer(key)
        self.analyzer.reset()
        self._aibus_addrs.clear()

    def set_baud(self, baudrate: int) -> None:
        self._bytes_per_sec = max(0.0, baudrate / 10.0)

    def set_bytes_per_sec(self, value: float) -> None:
        self._bytes_per_sec = max(0.0, value)

    def attach_source(self, source) -> None:
        self._source = source

        def reader(ts, data, origin=source):
            if origin is self._source:
                self.feed(ts, data)

        source.data_received.connect(reader)
        self._start_timers()

    def detach_source(self) -> None:
        source = self._source
        self._source = None
        if source is not None:
            try:
                source.data_received.disconnect()
            except Exception:
                pass
        self.flush()
        self.analyzer.drop_pending()
        self._emit_stats()
        self._stop_timers()
        self._updates.clear()

    def _start_timers(self) -> None:
        for timer in (self._ui_timer, self._idle_timer, self._stats_timer):
            if not timer.isActive():
                timer.start()

    def _stop_timers(self) -> None:
        for timer in (self._ui_timer, self._idle_timer, self._stats_timer):
            timer.stop()

    # ---------------------------------------------------------- 数据入口
    def feed(self, ts: float, data: bytes) -> None:
        if not data:
            return
        self._last_data_ts = ts
        self._last_ingest = time.monotonic()
        self._total_bytes += len(data)
        self._byte_events.append((self._last_ingest, len(data)))
        raws = self.framer.feed(bytes(data))
        if raws:
            self._consume(raws, ts)
            if len(self._pending) >= MAX_BATCH:
                self._flush_batch()

    def flush(self) -> None:
        raws = self.framer.flush()
        if raws:
            self._consume(raws, self._last_data_ts or time.time())
            self._flush_batch()

    def send(self, data: bytes) -> bool:
        if self._source is None:
            self.error.emit("尚未连接数据源")
            return False
        if not self._source.send(data):
            self.error.emit("发送失败：数据源未就绪")
            return False
        ts = time.time()
        kind = self.framer.kind
        if kind == "auto":
            kind = "rtu"
        decoded = decode_frame(data, kind)
        if kind == "aibus" and decoded.addr is not None:
            self._learn_aibus_addr(decoded.addr)
        frame = Frame(
            index=self._next_index(),
            ts=ts,
            raw=data,
            direction="TX",
            role="REQ" if decoded.func is not None else "?",
            addr=decoded.addr,
            func=decoded.func,
            param=decoded.param,
            status=decoded.status,
            summary=decoded.summary,
            fields=decoded.fields,
            note=decoded.note,
            protocol=kind,
        )
        frame.ambiguous = False
        frame.build_search_cache()
        updates = self.analyzer.process(frame, kind)
        frame.rebuild_dynamic()
        self._pending.append(frame)
        self._record(frame)
        self._remember_updates(updates)
        self._flush_batch()
        return True

    # ---------------------------------------------------------- 处理
    def _consume(self, raws: list[bytes], arrival_ts: float) -> None:
        timestamps = self._frame_times(raws, arrival_ts)
        kind = self.framer.kind
        hints = self._aibus_addrs if kind == "aibus" else None
        for raw, ts in zip(raws, timestamps):
            decoded = None
            try:
                decoded = decode_frame(raw, kind, hints)
            except Exception as exc:  # 坏帧不能打断接收循环
                self._report_error(f"解析异常：{type(exc).__name__}")
            if decoded is None:
                frame = Frame(
                    index=self._next_index(),
                    ts=ts,
                    raw=raw,
                    direction="RX",
                    status="NOISE",
                    summary="解析异常",
                    note=f"无法解析 {len(raw)} 字节",
                    protocol=kind,
                )
            else:
                frame = Frame(
                    index=self._next_index(),
                    ts=ts,
                    raw=raw,
                    direction="RX",
                    role=decoded.role,
                    addr=decoded.addr,
                    func=decoded.func,
                    param=decoded.param,
                    status=decoded.status,
                    summary=decoded.summary,
                    fields=decoded.fields,
                    note=decoded.note,
                    protocol=kind,
                )
                frame.ambiguous = decoded.ambiguous
                if kind == "aibus" and decoded.role == "REQ" and decoded.addr is not None:
                    self._learn_aibus_addr(decoded.addr)
            frame.build_search_cache()
            try:
                updates = self.analyzer.process(frame, kind)
            except Exception as exc:
                self._report_error(f"分析异常：{type(exc).__name__}")
                updates = []
            frame.rebuild_dynamic()
            self._pending.append(frame)
            self._record(frame)
            self._remember_updates(updates)

    def _frame_times(self, raws: list[bytes], arrival_ts: float) -> list[float]:
        rate = self._bytes_per_sec
        if rate <= 0 or not raws:
            return [arrival_ts] * len(raws)
        tail = self.framer.buffered()
        times = [0.0] * len(raws)
        for index in range(len(raws) - 1, -1, -1):
            times[index] = arrival_ts - tail / rate
            tail += len(raws[index])
        return times

    def _next_index(self) -> int:
        self._seq += 1
        return self._seq

    def _learn_aibus_addr(self, addr: int) -> None:
        """记录请求里出现过的仪表地址，用于校验不带地址的 AIBus 响应。"""

        if len(self._aibus_addrs) < 64:
            self._aibus_addrs.add(addr)

    def _remember_updates(self, frames: list[Frame]) -> None:
        for frame in frames:
            frame.rebuild_dynamic()
            self._updates[frame.index] = frame

    def _flush_batch(self) -> None:
        if not self._pending and not self._updates:
            return
        batch = self._pending
        self._pending = []
        updates = list(self._updates.values())
        self._updates.clear()

        self._clock.start()
        try:
            if batch:
                self.frames_ready.emit(batch)
            if updates:
                self.frames_updated.emit(updates)
        except Exception as exc:
            self._report_error(f"界面刷新异常：{exc}")
        elapsed = self._clock.nsecsElapsed() / 1e6
        self._flush_ms = elapsed if self._flush_ms <= 0 else self._flush_ms * 0.8 + elapsed * 0.2

    def _check_idle(self) -> None:
        if self.framer.buffered() <= 0:
            return
        if time.monotonic() - self._last_ingest < IDLE_GAP_S:
            return
        raws = self.framer.flush()
        if raws:
            self._consume(raws, self._last_data_ts or time.time())
            self._flush_batch()

    def _emit_stats(self) -> None:
        updates = self.analyzer.sweep()
        self._remember_updates(updates)
        if self._updates:
            self._flush_batch()
        metrics = self.analyzer.metrics()
        metrics["buffered"] = self.framer.buffered()
        metrics["bytes_rate"] = self._byte_rate()
        metrics["total_bytes"] = self._total_bytes
        metrics["ui_ms"] = round(self._flush_ms, 2)
        self.metrics_ready.emit(metrics)
        self.groups_ready.emit(self.analyzer.group_rows())

    def _byte_rate(self) -> float:
        cutoff = time.monotonic() - 1.0
        while self._byte_events and self._byte_events[0][0] < cutoff:
            self._byte_events.popleft()
        return float(sum(size for _ts, size in self._byte_events))

    def _report_error(self, text: str) -> None:
        now = time.monotonic()
        if self._error_times and now - self._error_times[-1] < 0.5:
            return
        self._error_times.append(now)
        self.error.emit(text)

    # ---------------------------------------------------------- 录制
    def _record(self, frame: Frame) -> None:
        if self._recorder is None:
            return
        if not self._recorder.add(frame):
            self.stop_recording()
            self.error.emit("录制写入失败，已停止录制")

    def start_recording(self, path: str | Path, meta: dict) -> None:
        self.stop_recording()
        self._recorder = TraceRecorder(path, meta)

    def stop_recording(self) -> None:
        if self._recorder is not None:
            self._recorder.close()
            self._recorder = None

    @property
    def recording(self) -> bool:
        return self._recorder is not None

    # ---------------------------------------------------------- 清空
    def reset(self) -> None:
        self._pending.clear()
        self._updates.clear()
        self._byte_events.clear()
        self._total_bytes = 0
        self._flush_ms = 0.0
        self.framer.reset()
        self.analyzer.reset()
        self._aibus_addrs.clear()
        self._seq = 0
        self._last_data_ts = 0.0
        self.cleared.emit()
