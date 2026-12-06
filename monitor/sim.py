"""模拟数据源：无需硬件即可看到帧流、周期和异常。

场景：两个从站被轮询（5Hz / 2Hz），另有一个 1Hz 写寄存器事务；
周期性注入异常响应、CRC 错和丢响应，便于演示"找问题"。
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from .protocol import append_crc
from .transport import BaseTransport


@dataclass
class _Poll:
    addr: int
    func: int
    start: int
    qty: int
    period: float
    offset: float
    kind: str
    count: int = 0


def _read_request(addr: int, start: int, qty: int) -> bytes:
    body = bytes([addr, 0x03]) + start.to_bytes(2, "big") + qty.to_bytes(2, "big")
    return append_crc(body)


def _read_response(addr: int, values: list[int]) -> bytes:
    payload = b"".join((value & 0xFFFF).to_bytes(2, "big") for value in values)
    return append_crc(bytes([addr, 0x03, len(payload)]) + payload)


def _write_request(addr: int, register: int, value: int) -> bytes:
    body = bytes([addr, 0x06]) + register.to_bytes(2, "big") + (value & 0xFFFF).to_bytes(2, "big")
    return append_crc(body)


def _exception(addr: int, code: int) -> bytes:
    return append_crc(bytes([addr, 0x83, code]))


class SimSource(BaseTransport):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._rand = random.Random(20261206)

    def run(self) -> None:
        self.connected.emit()
        base_mono = time.monotonic()
        base_wall = time.time()

        polls = [
            _Poll(0x01, 0x03, 0x0000, 10, 0.200, 0.020, "read"),
            _Poll(0x02, 0x03, 0x0010, 4, 0.500, 0.120, "read"),
            _Poll(0x01, 0x06, 0x0001, 1, 1.000, 0.360, "write"),
        ]
        next_due = {index: base_mono + poll.offset for index, poll in enumerate(polls)}
        events: list[tuple[float, bytes]] = []
        last_out = base_mono - 0.001

        def wall(mono: float) -> float:
            return base_wall + (mono - base_mono) * 1.0

        while self._running and not self.isInterruptionRequested():
            now = time.monotonic()

            for index, poll in enumerate(polls):
                if now < next_due[index]:
                    continue
                due = next_due[index]
                next_due[index] = due + poll.period
                if next_due[index] < now - poll.period:
                    next_due[index] = now
                poll.count += 1

                if poll.kind == "read":
                    if poll.func == 0x03:
                        request = _read_request(poll.addr, poll.start, poll.qty)
                        if due <= last_out:
                            due = last_out + 0.0002
                        last_out = due
                        self.data_received.emit(wall(due), request)
                        skip, bad_crc, exception = self._anomaly(poll)
                        if skip:
                            continue
                        latency = self._rand.uniform(0.008, 0.022)
                        if poll.addr == 0x02 and poll.count % 11 == 0:
                            latency = 0.080
                        if exception:
                            response = _exception(poll.addr, 0x02)
                        else:
                            values = self._values(poll, due - base_mono)
                            response = _read_response(poll.addr, values)
                        if bad_crc:
                            response = response[:-1] + bytes([response[-1] ^ 0xFF])
                        events.append((due + latency, response))
                elif poll.kind == "write":
                    value = 1000 + poll.count % 200
                    frame = _write_request(poll.addr, poll.start, value)
                    if due <= last_out:
                        due = last_out + 0.0002
                    last_out = due
                    self.data_received.emit(wall(due), frame)
                    if poll.count % 17 != 0:
                        events.append((due + self._rand.uniform(0.010, 0.024), frame))

            for due, payload in sorted(
                [item for item in events if item[0] <= now], key=lambda item: item[0]
            ):
                if due <= last_out:
                    due = last_out + 0.0002
                last_out = due
                self.data_received.emit(wall(due), payload)
            events = sorted(
                [item for item in events if item[0] > now], key=lambda item: item[0]
            )

            self.msleep(1)

        self.disconnected.emit()

    def _anomaly(self, poll: _Poll) -> tuple[bool, bool, bool]:
        if poll.count % 21 == 0:
            return True, False, False
        if poll.count % 9 == 0:
            return False, False, True
        if poll.count % 14 == 0:
            return False, True, False
        return False, False, False

    @staticmethod
    def _values(poll: _Poll, seconds: float) -> list[int]:
        base = int(seconds * 10.0)
        if poll.addr == 0x01:
            return [(base + offset) & 0xFFFF for offset in range(poll.qty)]
        return [(100 + base + offset * 7) & 0xFFFF for offset in range(poll.qty)]
