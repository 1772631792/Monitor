"""串口线程：逐次读取并携带精确到达时间，便于计算帧间周期。"""

from __future__ import annotations

import time

import serial
from serial.tools import list_ports

from .transport import BaseTransport

_PARITY = {
    "None": serial.PARITY_NONE,
    "Even": serial.PARITY_EVEN,
    "Odd": serial.PARITY_ODD,
    "Mark": serial.PARITY_MARK,
    "Space": serial.PARITY_SPACE,
}
_STOPBITS = {1: serial.STOPBITS_ONE, 1.5: serial.STOPBITS_ONE_POINT_FIVE, 2: serial.STOPBITS_TWO}
_BYTESIZE = {8: serial.EIGHTBITS, 7: serial.SEVENBITS, 6: serial.SIXBITS, 5: serial.FIVEBITS}

_READ_BATCH = 256 * 1024


def list_ports_sorted() -> list:
    ports = list(list_ports.comports())

    def sort_key(port):
        text = (port.device or "").upper()
        usb = any(token in (port.description or "").upper()
                  for token in ("USB", "CH34", "CP210", "FT232", "SILICON"))
        digits = "".join(ch for ch in text if ch.isdigit())
        number = int(digits) if digits else 9999
        return (0 if usb else 1, number, text)

    return sorted(ports, key=sort_key)


class SerialTransport(BaseTransport):
    def __init__(
        self,
        port: str,
        baudrate: int,
        bytesize: int = 8,
        parity: str = "None",
        stopbits: int = 1,
        flow: str = "None",
        parent=None,
    ):
        super().__init__(parent)
        self.port = port
        self.baudrate = baudrate
        self.bytesize = bytesize
        self.parity = parity
        self.stopbits = stopbits
        self.flow = flow
        self.bytes_received = 0
        self._serial: serial.Serial | None = None

    def send(self, data: bytes) -> bool:
        self._mutex.lock()
        try:
            if self._serial is None or not self._serial.is_open:
                return False
            self._serial.write(data)
            self._serial.flush()
            return True
        except Exception as exc:
            self.error_occurred.emit(str(exc))
            return False
        finally:
            self._mutex.unlock()

    def stop(self) -> None:
        self._running = False
        self.requestInterruption()
        serial_obj = self._serial
        if serial_obj is not None:
            try:
                serial_obj.cancel_read()
            except Exception:
                pass
        self.wait(3000)

    def run(self) -> None:
        try:
            self._serial = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=_BYTESIZE.get(self.bytesize, serial.EIGHTBITS),
                parity=_PARITY.get(self.parity, serial.PARITY_NONE),
                stopbits=_STOPBITS.get(self.stopbits, serial.STOPBITS_ONE),
                rtscts=self.flow == "Hardware",
                xonxoff=self.flow == "Software",
                timeout=0,
                write_timeout=1,
            )
        except Exception as exc:
            self.error_occurred.emit(f"打开 {self.port} 失败：{exc}")
            return

        self.connected.emit()
        while self._running and not self.isInterruptionRequested():
            serial_obj = self._serial
            if serial_obj is None or not serial_obj.is_open:
                break
            try:
                waiting = serial_obj.in_waiting
            except Exception as exc:
                if self._running:
                    self.error_occurred.emit(str(exc))
                break
            if waiting:
                try:
                    chunk = serial_obj.read(min(waiting, _READ_BATCH))
                except Exception as exc:
                    if self._running:
                        self.error_occurred.emit(str(exc))
                    break
                if chunk:
                    self.bytes_received += len(chunk)
                    self.data_received.emit(time.time(), chunk)
            else:
                self.msleep(1)

        serial_obj = self._serial
        self._serial = None
        if serial_obj is not None:
            try:
                serial_obj.close()
            except Exception:
                pass
        self.disconnected.emit()
