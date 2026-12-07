"""时序分析：同组帧周期、频率、抖动、请求-响应配对与超时。"""

from __future__ import annotations

import statistics
import time
from collections import deque
from dataclasses import dataclass, field

from .model import (
    AIBUS_CMD_NAMES,
    AIBUS_PARAM_NAMES,
    ERROR_STATUSES,
    FUNC_NAMES,
    ROLE_LABELS,
    Frame,
    fmt_ms,
)
from .protocol import FINS_COMMAND_NAMES

MAX_GROUPS = 400
MAX_PENDING_PER_KEY = 48


@dataclass
class GroupStat:
    key: str
    label: str
    count: int = 0
    last_ts: float | None = None
    last_interval: float | None = None
    intervals: deque[float] = field(default_factory=lambda: deque(maxlen=40))
    last_frame: Frame | None = None

    def add(self, ts: float) -> float | None:
        interval = None
        if self.last_ts is not None:
            delta = (ts - self.last_ts) * 1000.0
            if delta >= 0:
                interval = delta
                self.last_interval = delta
                self.intervals.append(delta)
        self.last_ts = ts
        self.count += 1
        return interval

    @property
    def period_ms(self) -> float | None:
        if not self.intervals:
            return None
        return statistics.median(self.intervals)

    @property
    def hz(self) -> float | None:
        period = self.period_ms
        if not period or period <= 0:
            return None
        return 1000.0 / period

    @property
    def jitter_ms(self) -> float | None:
        if len(self.intervals) < 2:
            return None
        return statistics.pstdev(self.intervals)

    @property
    def regular(self) -> bool:
        period = self.period_ms
        jitter = self.jitter_ms
        if period is None or jitter is None or period <= 0:
            return False
        if self.count < 6 or len(self.intervals) < 5:
            return False
        return jitter / period < 0.06

    def snapshot(self) -> dict:
        """一次算完周期/频率/抖动/规律，避免刷新时重复遍历区间样本。"""

        period = self.period_ms
        jitter = self.jitter_ms
        hz = 1000.0 / period if period else None
        regular = (
            period is not None
            and jitter is not None
            and period > 0
            and self.count >= 6
            and len(self.intervals) >= 5
            and jitter / period < 0.06
        )
        return {
            "period_ms": period,
            "hz": hz,
            "jitter_ms": jitter,
            "regular": regular,
        }


class Analyzer:
    """给每帧补上周期、配对、超时状态，并维护分组统计。"""

    def __init__(self, timeout_ms: float = 600.0, echo_window_ms: float = 250.0):
        self.timeout_ms = timeout_ms
        self.echo_window_ms = echo_window_ms
        self.groups: dict[str, GroupStat] = {}
        self.pending: dict[tuple[int, int], list[Frame]] = {}
        self.echo: dict[tuple[int, int], Frame] = {}
        self.last_ts: float | None = None
        self.total = 0
        self.errors = 0
        self.timeouts = 0
        self._stamps: deque[float] = deque()

    def reset(self) -> None:
        self.groups.clear()
        self.pending.clear()
        self.echo.clear()
        self.last_ts = None
        self.total = 0
        self.errors = 0
        self.timeouts = 0
        self._stamps.clear()

    def process(self, frame: Frame, kind: str) -> list[Frame]:
        updates: list[Frame] = []

        self._refine_role(frame)

        key, label = self._group_of(frame, kind)
        frame.group_key = key
        frame.group_label = label
        stat = self.groups.get(key)
        if stat is None and len(self.groups) < MAX_GROUPS:
            stat = GroupStat(key, label)
            self.groups[key] = stat

        if self.last_ts is not None:
            frame.dt_ms = max(0.0, (frame.ts - self.last_ts) * 1000.0)
        if stat is not None:
            frame.period_ms = stat.add(frame.ts)
            stat.last_frame = frame
        else:
            frame.period_ms = None
        self.last_ts = frame.ts

        # 请求 / 响应配对：AIBus 响应不带功能码，按地址配对；Modbus 按地址+功能码
        if frame.protocol == "aibus":
            self._pair_aibus(frame, updates)
        elif frame.protocol == "fins":
            self._pair_fins(frame, updates)
        elif frame.protocol == "compoway":
            self._pair_compoway(frame, updates)
        else:
            self._pair_modbus(frame, updates)

        self.total += 1
        if frame.status in ERROR_STATUSES or frame.status == "EXC":
            self.errors += 1
        self._stamps.append(frame.ts)
        return updates

    def _pair_modbus(self, frame: Frame, updates: list[Frame]) -> None:
        pair_func = (frame.func & 0x7F) if frame.func is not None else None
        if frame.role == "REQ" and pair_func is not None:
            if frame.addr == 0:
                frame.pair_text = "广播"
            else:
                frame.pair_text = "等待"
                queue = self.pending.setdefault((frame.addr, pair_func), [])
                queue.append(frame)
                if len(queue) > MAX_PENDING_PER_KEY:
                    queue.pop(0).pair_text = "未跟踪"
        elif frame.role == "RSP" and pair_func is not None:
            queue = self.pending.get((frame.addr, pair_func))
            if queue:
                request = queue.pop(0)
                if not queue:
                    self.pending.pop((frame.addr, pair_func), None)
                self._link(frame, request, updates)
            else:
                frame.pair_text = "无请求"

    def _pair_aibus(self, frame: Frame, updates: list[Frame]) -> None:
        if frame.role == "REQ":
            if frame.func == 0x43:
                # 写命令不排队等响应，避免把正常回显误判成超时
                frame.pair_text = "写命令"
                return
            if frame.addr is None:
                frame.pair_text = "地址未知"
                return
            frame.pair_text = "等待"
            key = (frame.addr, 0x52)
            queue = self.pending.setdefault(key, [])
            queue.append(frame)
            if len(queue) > MAX_PENDING_PER_KEY:
                queue.pop(0).pair_text = "未跟踪"
        elif frame.role == "RSP":
            if frame.addr is None:
                frame.pair_text = "地址未知"
                return
            key = (frame.addr, 0x52)
            queue = self.pending.get(key)
            if queue:
                request = queue.pop(0)
                if not queue:
                    self.pending.pop(key, None)
                self._link(frame, request, updates)
            else:
                frame.pair_text = "无请求"

    def _pair_compoway(self, frame: Frame, updates: list[Frame]) -> None:
        """CompoWay/F 响应不带命令文本，按节点先进先出配对。"""

        if frame.role not in ("REQ", "RSP"):
            return
        if frame.addr is None:
            frame.pair_text = "地址未知"
            return
        key = (frame.addr, 0)
        if frame.role == "REQ":
            frame.pair_text = "等待"
            queue = self.pending.setdefault(key, [])
            queue.append(frame)
            if len(queue) > MAX_PENDING_PER_KEY:
                queue.pop(0).pair_text = "未跟踪"
        else:
            queue = self.pending.get(key)
            if queue:
                request = queue.pop(0)
                if not queue:
                    self.pending.pop(key, None)
                self._link(frame, request, updates)
            else:
                frame.pair_text = "无请求"

    def _pair_fins(self, frame: Frame, updates: list[Frame]) -> None:
        """FINS 请求/响应都有 MRC+SRC，按目标节点 + 命令码先进先出配对。"""

        if frame.func is None:
            return
        if frame.addr is None:
            frame.pair_text = "地址未知"
            return
        key = (frame.addr, frame.func)
        if frame.role == "REQ":
            frame.pair_text = "等待"
            queue = self.pending.setdefault(key, [])
            queue.append(frame)
            if len(queue) > MAX_PENDING_PER_KEY:
                queue.pop(0).pair_text = "未跟踪"
        elif frame.role == "RSP":
            queue = self.pending.get(key)
            if queue:
                request = queue.pop(0)
                if not queue:
                    self.pending.pop(key, None)
                self._link(frame, request, updates)
            else:
                frame.pair_text = "无请求"

    @staticmethod
    def _link(frame: Frame, request: Frame, updates: list[Frame]) -> None:
        latency = max(0.0, (frame.ts - request.ts) * 1000.0)
        request.pair_ms = latency
        request.pair_text = f"{fmt_ms(latency)} ms"
        if request.status == "OK":
            request.note = f"响应 {fmt_ms(latency)} ms"
        frame.pair_text = f"← #{request.index}"
        updates.append(request)

    def _refine_role(self, frame: Frame) -> None:
        if frame.direction == "TX":
            return
        if not frame.ambiguous:
            return
        key = (frame.addr, frame.func)
        prev = self.echo.get(key)
        close = (
            prev is not None
            and prev.raw == frame.raw
            and (frame.ts - prev.ts) * 1000.0 <= self.echo_window_ms
        )
        if close:
            frame.role = "RSP"
        else:
            frame.role = "REQ"
            self.echo[key] = frame
            if len(self.echo) > 2048:
                # 长时间运行且地址/功能码组合很多时，避免回显表无限增长
                self.echo.clear()

    @staticmethod
    def _group_of(frame: Frame, kind: str) -> tuple[str, str]:
        if frame.protocol == "can":
            if frame.addr is None:
                return "can:adapter", "CAN 适配器"
            label = f"CAN 0x{frame.addr:08X}" if frame.addr > 0x7FF else f"CAN 0x{frame.addr:03X}"
            return f"can:{frame.addr:X}", label
        if frame.protocol == "compoway":
            if frame.addr is None:
                return "compoway:other", "CW 其他"
            if frame.role == "RSP":
                return f"compoway:{frame.addr:02X}/rsp", f"CW {frame.addr:02X} · 响应"
            if frame.role == "REQ" and frame.func is not None:
                return (
                    f"compoway:{frame.addr:02X}/{frame.func:04X}/REQ",
                    f"CW {frame.addr:02X} {frame.func:04X} · 请求",
                )
            return f"compoway:{frame.addr:02X}", f"CW 节点 {frame.addr:02X}"
        if frame.protocol == "fins":
            if frame.func is None:
                return "fins:tcp", "FINS/TCP 节点地址"
            addr = f"{frame.addr:02X}" if frame.addr is not None else "--"
            name = FINS_COMMAND_NAMES.get(frame.func, f"命令 {frame.func:04X}")
            role = ROLE_LABELS.get(frame.role, "—")
            return (
                f"fins:{addr}/{frame.func:04X}/{frame.role}",
                f"FINS {addr} {name} · {role}",
            )
        if frame.protocol == "aibus":
            addr = frame.addr
            if addr is not None and frame.role == "RSP":
                return f"aibus:{addr:02X}/rsp", f"AI {addr:02X} 响应"
            if addr is not None and frame.func in AIBUS_CMD_NAMES:
                cmd = frame.func
                param = frame.param
                label_param = (
                    AIBUS_PARAM_NAMES.get(param, f"参数 {param:02X}")
                    if param is not None
                    else "参数 —"
                )
                key = f"aibus:{addr:02X}/{cmd:02X}/{param if param is not None else 0:02X}"
                label = f"AI {addr:02X} {cmd:02X} {AIBUS_CMD_NAMES[cmd]} {label_param}"
                return key, label
            return "aibus:other", "AI 其他"
        if frame.func is not None and frame.addr is not None:
            if frame.func & 0x80:
                name = "异常"
            else:
                name = FUNC_NAMES.get(frame.func & 0x7F, f"功能 {frame.func:02X}")
            role = ROLE_LABELS.get(frame.role, "—")
            key = f"{frame.addr:02X}/{frame.func:02X}/{frame.role}"
            label = f"{frame.addr:02X} {frame.func:02X} {name}"
            if frame.role != "?":
                label += f" · {role}"
            return key, label
        if kind == "text":
            prefix = frame.summary[:18] or "空行"
            return f"text:{prefix}", f"文本 · {prefix}"
        return f"raw:{len(frame.raw)}", f"原始 · {len(frame.raw)} 字节"

    def drop_pending(self) -> None:
        """停止监视时丢弃未完成的请求，避免事后被误标为超时。"""

        self.pending.clear()

    def sweep(self, now: float | None = None) -> list[Frame]:
        """把超过响应时限的请求标成超时，返回需要刷新的帧。"""

        now = time.time() if now is None else now
        expired: list[Frame] = []
        for key, queue in list(self.pending.items()):
            keep: list[Frame] = []
            for request in queue:
                waited = (now - request.ts) * 1000.0
                if waited >= self.timeout_ms:
                    request.pair_text = "超时"
                    request.status = "TIMEOUT"
                    request.note = f"超过 {self.timeout_ms:.0f} ms 未响应"
                    self.timeouts += 1
                    expired.append(request)
                else:
                    keep.append(request)
            if keep:
                self.pending[key] = keep
            else:
                self.pending.pop(key, None)
        return expired

    def metrics(self) -> dict:
        cutoff = max(self._stamps[-1] - 1.0, 0.0) if self._stamps else 0.0
        while self._stamps and self._stamps[0] < cutoff:
            self._stamps.popleft()
        return {
            "total": self.total,
            "errors": self.errors,
            "timeouts": self.timeouts,
            "rate": float(len(self._stamps)),
            "groups": len(self.groups),
        }

    def group_rows(self) -> list[dict]:
        return group_rows_from_stats(self.groups.values())


def group_rows_from_stats(stats) -> list[dict]:
    rows = []
    for stat in sorted(stats, key=lambda item: item.count, reverse=True):
        values = stat.snapshot()
        rows.append({
            "key": stat.key,
            "label": stat.label,
            "count": stat.count,
            "period_ms": values["period_ms"],
            "hz": values["hz"],
            "jitter_ms": values["jitter_ms"],
            "latest_ms": stat.last_interval,
            "regular": values["regular"],
            "addr": stat.last_frame.addr if stat.last_frame else None,
            "protocol": stat.last_frame.protocol if stat.last_frame else "",
            "last_frame": stat.last_frame,
        })
    return rows


def group_rows_from_frames(frames: list[Frame]) -> list[dict]:
    """离线 CSV 沿用相同分组和周期算法，不改动导入帧的配对状态。"""
    groups: dict[str, GroupStat] = {}
    for frame in frames:
        if not frame.group_key:
            frame.group_key, frame.group_label = Analyzer._group_of(frame, frame.protocol)
        stat = groups.get(frame.group_key)
        if stat is None:
            stat = GroupStat(frame.group_key, frame.group_label)
            groups[frame.group_key] = stat
        stat.add(frame.ts)
        stat.last_frame = frame
    return group_rows_from_stats(groups.values())
