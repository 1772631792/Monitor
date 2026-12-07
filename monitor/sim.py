"""模拟数据源：无需硬件即可看到帧流、周期和异常。

按当前协议生成流量：
- Modbus：两个从站轮询（5Hz / 2Hz）+ 1Hz 写寄存器；
- CompoWay/F：两个节点读参数 + 1Hz 写参数；
- FINS/TCP：节点地址握手 + DM 存储区读写。

三种场景都会周期性注入异常响应、校验错和丢响应，便于演示"找问题"。
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from .protocol import append_crc, compoway_bcc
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


def _compoway(text: str) -> bytes:
    body = text.encode("ascii")
    bcc = compoway_bcc(body + b"\x03")
    return b"\x02" + body + b"\x03" + f"{bcc:02X}".encode() + b"\r"


def _compoway_request(node: int, sid: int, command: str, data: str) -> bytes:
    return _compoway(f"{node:02d}00{sid:X}{command}{data}")


def _compoway_response(node: int, end: str, data: str = "") -> bytes:
    return _compoway(f"{node:02d}00{end}{data}")


def _break_bcc(frame: bytes) -> bytes:
    raw = bytearray(frame)
    current = chr(raw[-2])
    raw[-2] = ord("0" if current != "0" else "1")
    return bytes(raw)


def _fins_tcp(frame: bytes) -> bytes:
    return (
        b"FINS"
        + (len(frame) + 8).to_bytes(4, "big")
        + (2).to_bytes(4, "big")
        + b"\x00\x00\x00\x00"
        + frame
    )


def _fins_node_command(command: int, payload: bytes) -> bytes:
    return (
        b"FINS"
        + (8 + len(payload)).to_bytes(4, "big")
        + command.to_bytes(4, "big")
        + b"\x00\x00\x00\x00"
        + payload
    )


def _fins_request(dst: int, src: int, sid: int, mrc: int, src_code: int, data: bytes) -> bytes:
    return bytes([0x80, 0x00, 0x02, 0x00, dst, 0x00, 0x00, src, 0x00, sid, mrc, src_code]) + data


def _fins_response(
    dst: int,
    src: int,
    sid: int,
    mrc: int,
    src_code: int,
    code: bytes,
    data: bytes = b"",
) -> bytes:
    header = bytes([0xC0, 0x00, 0x02, 0x00, dst, 0x00, 0x00, src, 0x00, sid, mrc, src_code])
    return header + code + data


class SimSource(BaseTransport):
    def __init__(self, parent=None, protocol: str = "modbus_rtu"):
        super().__init__(parent)
        self.protocol = protocol
        self._rand = random.Random(20261206)
        self._sid = 0

    def run(self) -> None:
        self.connected.emit()
        base_mono = time.monotonic()
        base_wall = time.time()

        if self.protocol == "compoway":
            self._run_compoway(base_mono, base_wall)
        elif self.protocol == "fins":
            self._run_fins(base_mono, base_wall)
        elif self.protocol == "can":
            self._run_can(base_mono, base_wall)
        else:
            self._run_modbus(base_mono, base_wall)

        self.disconnected.emit()

    # ---------------------------------------------------------- Modbus
    def _run_modbus(self, base_mono: float, base_wall: float) -> None:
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

            last_out = self._flush_events(events, now, wall, last_out)
            self.msleep(1)

    # ---------------------------------------------------------- CompoWay/F
    def _run_compoway(self, base_mono: float, base_wall: float) -> None:
        polls = [
            {"node": 0, "command": "3005", "data": "3001", "period": 0.2, "offset": 0.02,
             "write": False, "count": 0},
            {"node": 1, "command": "3005", "data": "3002", "period": 0.5, "offset": 0.12,
             "write": False, "count": 0},
            {"node": 0, "command": "3006", "data": "3001", "period": 1.0, "offset": 0.36,
             "write": True, "count": 0},
        ]
        next_due = {index: base_mono + poll["offset"] for index, poll in enumerate(polls)}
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
                next_due[index] = due + poll["period"]
                if next_due[index] < now - poll["period"]:
                    next_due[index] = now
                poll["count"] += 1
                count = poll["count"]

                sid = count % 10
                payload = poll["data"]
                if poll["write"]:
                    payload += f"{1000 + count % 200:08X}"
                request = _compoway_request(poll["node"], sid, poll["command"], payload)
                if due <= last_out:
                    due = last_out + 0.0002
                last_out = due
                self.data_received.emit(wall(due), request)

                if count % 19 == 0:
                    continue
                latency = self._rand.uniform(0.008, 0.022)
                if poll["write"]:
                    response = _compoway_response(poll["node"], "00")
                elif count % 13 == 0:
                    response = _compoway_response(poll["node"], "0F", "01")
                else:
                    value = 1000 + (count * 7 + poll["node"] * 3) % 9000
                    response = _compoway_response(poll["node"], "00", f"{value:08X}")
                if count % 9 == 0:
                    response = _break_bcc(response)
                events.append((due + latency, response))

            last_out = self._flush_events(events, now, wall, last_out)
            self.msleep(1)

    # ---------------------------------------------------------- FINS/TCP
    def _run_fins(self, base_mono: float, base_wall: float) -> None:
        # 建立连接后的节点地址握手
        self.data_received.emit(
            base_wall, _fins_node_command(0, (0xC8).to_bytes(4, "big"))
        )
        self.data_received.emit(
            base_wall + 0.003, _fins_node_command(1, (0x01).to_bytes(4, "big"))
        )

        polls = [
            {"dst": 1, "start": 0x0064, "qty": 10, "period": 0.2, "offset": 0.02, "write": False},
            {"dst": 2, "start": 0x0100, "qty": 4, "period": 0.5, "offset": 0.12, "write": False},
            {"dst": 1, "start": 0x0100, "qty": 2, "period": 1.0, "offset": 0.36, "write": True},
        ]
        next_due = {index: base_mono + poll["offset"] for index, poll in enumerate(polls)}
        counts = {index: 0 for index in range(len(polls))}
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
                next_due[index] = due + poll["period"]
                if next_due[index] < now - poll["period"]:
                    next_due[index] = now
                counts[index] += 1
                count = counts[index]
                self._sid = (self._sid + 1) & 0xFF

                if poll["write"]:
                    values = 1000 + count % 200
                    data = (
                        bytes([0x82])
                        + poll["start"].to_bytes(3, "big")
                        + poll["qty"].to_bytes(2, "big")
                        + values.to_bytes(2, "big")
                    )
                else:
                    data = (
                        bytes([0x82])
                        + poll["start"].to_bytes(3, "big")
                        + poll["qty"].to_bytes(2, "big")
                    )
                request = _fins_tcp(
                    _fins_request(poll["dst"], 0xC8, self._sid, 0x01, 0x01, data)
                )
                if due <= last_out:
                    due = last_out + 0.0002
                last_out = due
                self.data_received.emit(wall(due), request)

                if count % 17 == 0:
                    continue
                latency = self._rand.uniform(0.008, 0.022)
                if not poll["write"] and count % 11 == 0:
                    fin = _fins_response(
                        dst=0xC8,
                        src=poll["dst"],
                        sid=self._sid,
                        mrc=0x01,
                        src_code=0x01,
                        code=b"\x11\x01",
                    )
                else:
                    if poll["write"]:
                        values = b""
                    else:
                        base = int((due - base_mono) * 10.0)
                        values = b"".join(
                            ((base + offset * 3) & 0xFFFF).to_bytes(2, "big")
                            for offset in range(poll["qty"])
                        )
                    fin = _fins_response(
                        dst=0xC8,
                        src=poll["dst"],
                        sid=self._sid,
                        mrc=0x01,
                        src_code=0x01,
                        code=b"\x00\x00",
                        data=values,
                    )
                events.append((due + latency, _fins_tcp(fin)))

            last_out = self._flush_events(events, now, wall, last_out)
            self.msleep(1)

    # ---------------------------------------------------------- CAN / SLCAN
    def _run_can(self, base_mono: float, base_wall: float) -> None:
        # 适配器版本信息，随后是总线上的广播帧
        self.data_received.emit(base_wall, b"V1013\r")
        polls = [
            {"id": 0x100, "ext": False, "dlc": 8, "period": 0.02, "offset": 0.02,
             "remote": False, "count": 0},
            {"id": 0x200, "ext": False, "dlc": 4, "period": 0.10, "offset": 0.05,
             "remote": False, "count": 0},
            {"id": 0x18FEF100, "ext": True, "dlc": 8, "period": 0.20, "offset": 0.10,
             "remote": False, "count": 0},
            {"id": 0x300, "ext": False, "dlc": 4, "period": 1.0, "offset": 0.30,
             "remote": True, "count": 0},
        ]
        next_due = {index: base_mono + poll["offset"] for index, poll in enumerate(polls)}

        def wall(mono: float) -> float:
            return base_wall + (mono - base_mono) * 1.0

        while self._running and not self.isInterruptionRequested():
            now = time.monotonic()
            for index, poll in enumerate(polls):
                if now < next_due[index]:
                    continue
                due = next_due[index]
                next_due[index] = due + poll["period"]
                if next_due[index] < now - poll["period"]:
                    next_due[index] = now
                poll["count"] += 1
                count = poll["count"]

                if poll["remote"]:
                    line = self._can_remote(poll["id"], poll["dlc"], poll["ext"])
                else:
                    base = int((due - base_mono) * 1000) & 0xFFFF
                    data = self._can_payload(poll["id"], base, poll["dlc"])
                    if poll["id"] == 0x100 and count % 17 == 0:
                        data = data[:4]
                    line = self._can_data(poll["id"], data, poll["ext"], poll["dlc"])
                self.data_received.emit(wall(due), line)

            self.msleep(1)

    @staticmethod
    def _can_payload(can_id: int, base: int, dlc: int) -> bytes:
        if can_id == 0x100:
            return bytes([base & 0xFF, (base >> 8) & 0xFF, 0x10, 0x20, 0x30, 0x40,
                          (~base) & 0xFF, ((~base) >> 8) & 0xFF])[:dlc]
        if can_id == 0x200:
            value = 200 + base % 500
            return value.to_bytes(2, "big") + b"\x01\x00"[:max(0, dlc - 2)]
        return bytes([(base + offset * 11) & 0xFF for offset in range(dlc)])

    @staticmethod
    def _can_data(can_id: int, data: bytes, extended: bool, dlc: int | None = None) -> bytes:
        prefix = b"T" if extended else b"t"
        id_text = f"{can_id:08X}" if extended else f"{can_id:03X}"
        dlc = len(data) if dlc is None else dlc
        return prefix + id_text.encode() + f"{dlc:X}".encode() + data.hex().upper().encode() + b"\r"

    @staticmethod
    def _can_remote(can_id: int, dlc: int, extended: bool) -> bytes:
        prefix = b"R" if extended else b"r"
        id_text = f"{can_id:08X}" if extended else f"{can_id:03X}"
        return prefix + id_text.encode() + f"{dlc:X}".encode() + b"\r"

    # ---------------------------------------------------------- 公共
    def _flush_events(self, events, now: float, wall, last_out: float) -> float:
        for due, payload in sorted(
            [item for item in events if item[0] <= now], key=lambda item: item[0]
        ):
            if due <= last_out:
                due = last_out + 0.0002
            last_out = due
            self.data_received.emit(wall(due), payload)
        events[:] = sorted(
            [item for item in events if item[0] > now], key=lambda item: item[0]
        )
        return last_out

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
