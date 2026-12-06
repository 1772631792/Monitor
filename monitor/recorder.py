"""录制 / 回放 / 导出：.jsonl 轨迹保留每帧时间戳。"""

from __future__ import annotations

import csv
import json
import time
from dataclasses import dataclass
from pathlib import Path

from .model import Frame, fmt_ms
from .transport import BaseTransport


class TraceRecorder:
    def __init__(self, path: str | Path, meta: dict):
        self.path = Path(path)
        self._file = self.path.open("w", encoding="utf-8", buffering=256 * 1024)
        self._t0: float | None = None
        self._last_flush = time.monotonic()
        self.error: str | None = None
        payload = {"type": "meta", **meta, "created": time.strftime("%Y-%m-%d %H:%M:%S")}
        self._write(payload)
        self._flush()

    def add(self, frame: Frame) -> bool:
        if self._t0 is None:
            self._t0 = frame.ts
        return self._write({
            "type": "frame",
            "t": round(frame.ts - self._t0, 6),
            "dir": frame.direction,
            "hex": frame.raw.hex(),
        })

    def close(self) -> None:
        if self._file.closed:
            return
        try:
            self._file.flush()
        except OSError:
            pass
        try:
            self._file.close()
        except OSError:
            pass

    def _flush(self) -> None:
        try:
            self._file.flush()
            self._last_flush = time.monotonic()
        except OSError as exc:
            self.error = str(exc)

    def _write(self, payload: dict) -> bool:
        if self.error is not None:
            return False
        try:
            self._file.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except OSError as exc:
            self.error = str(exc)
            self.close()
            return False
        # 缓冲写盘：最多 0.5 秒落一次，避免高帧率时每帧一次系统调用。
        if time.monotonic() - self._last_flush >= 0.5:
            self._flush()
        return self.error is None


def load_trace(path: str | Path) -> tuple[dict, list[tuple[float, bytes, str]]]:
    meta: dict = {}
    records: list[tuple[float, bytes, str]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if item.get("type") == "meta":
                meta = item
                continue
            if item.get("type") != "frame":
                continue
            try:
                records.append((
                    float(item.get("t", 0.0)),
                    bytes.fromhex(item.get("hex", "")),
                    str(item.get("dir", "RX")),
                ))
            except (ValueError, TypeError):
                continue
    records.sort(key=lambda record: record[0])
    return meta, records


def export_csv(path: str | Path, frames: list[Frame]) -> None:
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow([
            "序号", "时间", "间隔ms", "周期ms", "方向", "地址", "功能",
            "长度", "摘要", "配对", "状态", "HEX",
        ])
        for frame in frames:
            writer.writerow([
                frame.index,
                frame.time_text,
                fmt_ms(frame.dt_ms),
                fmt_ms(frame.period_ms),
                frame.role_text,
                f"0x{frame.addr:02X}" if frame.addr is not None else "",
                f"0x{frame.func:02X}" if frame.func is not None else "",
                len(frame.raw),
                frame.summary,
                frame.pair_text,
                frame.status_text,
                frame.raw.hex(" ").upper(),
            ])


@dataclass
class _Record:
    t: float
    raw: bytes


class ReplayTransport(BaseTransport):
    """按原始时间间隔回放录制的帧。"""

    def __init__(self, records: list[tuple[float, bytes, str]], speed: float = 1.0, parent=None):
        super().__init__(parent)
        self.speed = max(0.1, float(speed))
        self.records = [_Record(t / self.speed, raw) for t, raw, _dir in records]

    def run(self) -> None:
        if not self.records:
            self._fail("回放文件里没有帧")
            self.disconnected.emit()
            return
        self.connected.emit()
        base_mono = time.monotonic()
        base_wall = time.time()
        for record in self.records:
            if not self._running or self.isInterruptionRequested():
                break
            target = base_mono + record.t
            while self._running and not self.isInterruptionRequested():
                remaining = target - time.monotonic()
                if remaining <= 0:
                    break
                self.msleep(min(20, max(1, int(remaining * 1000))))
            if not self._running:
                break
            self.data_received.emit(base_wall + record.t, record.raw)
        self.disconnected.emit()
