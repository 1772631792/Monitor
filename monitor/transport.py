"""网络数据源：统一 data_received(时间戳, 字节) / send / stop 接口。"""

from __future__ import annotations

import socket
import time

from PySide6.QtCore import QMutex, QThread, Signal


class BaseTransport(QThread):
    data_received = Signal(float, object)
    error_occurred = Signal(str)
    connected = Signal()
    disconnected = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = True
        self._mutex = QMutex()
        self._sock: socket.socket | None = None

    def send(self, data: bytes) -> bool:
        return False

    def stop(self) -> None:
        self._running = False
        self.requestInterruption()
        self._close_socket()
        self.wait(2500)

    def _close_socket(self) -> None:
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _fail(self, message: str) -> None:
        if self._running:
            self.error_occurred.emit(message)

    def _emit(self, chunk: bytes) -> None:
        if chunk:
            self.data_received.emit(time.time(), chunk)


class TcpClientTransport(BaseTransport):
    def __init__(self, host: str, port: int, parent=None):
        super().__init__(parent)
        self.host = host
        self.port = port

    def send(self, data: bytes) -> bool:
        if self._sock is None:
            return False
        try:
            self._sock.sendall(data)
            return True
        except OSError as exc:
            self._fail(str(exc))
            return False

    def run(self) -> None:
        try:
            sock = socket.create_connection((self.host, self.port), timeout=3.0)
        except OSError as exc:
            self._fail(f"连接 {self.host}:{self.port} 失败：{exc}")
            return
        sock.settimeout(0.2)
        self._sock = sock
        self.connected.emit()
        while self._running and not self.isInterruptionRequested():
            try:
                chunk = sock.recv(8192)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            self._emit(chunk)
        self._close_socket()
        if self._running:
            self._fail("对端已关闭连接")
        self.disconnected.emit()


class TcpServerTransport(BaseTransport):
    def __init__(self, port: int, host: str = "0.0.0.0", parent=None):
        super().__init__(parent)
        self.host = host or "0.0.0.0"
        self.port = port
        self._client: socket.socket | None = None

    def send(self, data: bytes) -> bool:
        if self._client is None:
            return False
        try:
            self._client.sendall(data)
            return True
        except OSError as exc:
            self._fail(str(exc))
            return False

    def run(self) -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.settimeout(0.2)
        try:
            server.bind((self.host, self.port))
            server.listen(1)
        except OSError as exc:
            server.close()
            self._fail(f"TCP 端口 {self.port} 监听失败：{exc}")
            return
        self._sock = server
        self.connected.emit()

        while self._running and not self.isInterruptionRequested():
            try:
                client, _addr = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            client.settimeout(0.2)
            self._client = client
            while self._running and not self.isInterruptionRequested():
                try:
                    chunk = client.recv(8192)
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not chunk:
                    break
                self._emit(chunk)
            self._client = None
            try:
                client.close()
            except OSError:
                pass

        self._close_socket()
        self.disconnected.emit()
