"""Nonblocking USB link, owned by the PyQt GUI thread. Arduino watchdog is independent."""
import time
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

class ConveyorController(QObject):
    line_received = pyqtSignal(str)
    link_changed = pyqtSignal(bool, str)
    fault = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.port = None
        self.ready = False
        self.buffer = bytearray()
        self.boot_until = 0.0
        self.last_ping = 0.0
        self.last_pong = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(20)
        self.timer.timeout.connect(self._poll)

    @property
    def opened(self):
        return self.port is not None

    def open(self, name):
        if self.opened:
            return
        try:
            import serial
            self.port = serial.Serial(name, 115200, timeout=0, write_timeout=0.05)
        except Exception as exc:
            self.port = None
            self.link_changed.emit(False, f"Arduino 연결 실패: {exc}")
            return
        self.ready = False
        self.buffer.clear()
        now = time.monotonic()
        self.boot_until = now + 2.5  # Nano may reset when the port is opened.
        self.last_ping = 0.0
        self.last_pong = self.boot_until
        self.link_changed.emit(False, "Arduino 부팅/연결 확인 중")
        self.timer.start()

    def _write(self, line):
        if not self.opened:
            return False
        try:
            data = (line + "\n").encode("ascii")
            if self.port.write(data) != len(data):
                raise OSError("partial serial write")
            return True
        except Exception as exc:
            self._disconnect(f"Arduino 통신 오류: {exc}")
            return False

    def send(self, line):
        return bool(self.ready and self._write(line))

    def _poll(self):
        if not self.opened:
            return
        now = time.monotonic()
        try:
            self.buffer.extend(self.port.read(min(self.port.in_waiting, 4096)))
            while b"\n" in self.buffer:
                raw, _, rest = self.buffer.partition(b"\n")
                self.buffer = bytearray(rest)
                line = raw.decode("ascii", errors="replace").strip()
                if line == "PONG":
                    self.last_pong = now
                    if not self.ready and now >= self.boot_until:
                        self.ready = True
                        self.link_changed.emit(True, "Arduino 연결됨 · HOME 설정 필요")
                elif line == "CONVEYOR READY" and self.ready:
                    self._disconnect("Arduino 재부팅 감지 · HOME 재설정 필요")
                    return
                elif line:
                    self.line_received.emit(line)
                if not self.opened:
                    return
            if len(self.buffer)>4096:
                raise OSError("serial line too long")
        except Exception as exc:
            self._disconnect(f"Arduino 수신 오류: {exc}")
            return
        if now < self.boot_until:
            return
        if now - self.last_pong > 2.5:
            self._disconnect("Arduino 응답 시간 초과")
            return
        if now - self.last_ping >= 0.4:
            self.last_ping = now
            self._write("PING")

    def _disconnect(self, reason):
        self.timer.stop()
        port, self.port = self.port, None
        self.ready = False
        if port is not None:
            try:
                port.write(b"STOP\n")
            except Exception:
                pass
            try:
                port.close()
            except Exception:
                pass
        self.link_changed.emit(False, reason)

    def close(self):
        self._disconnect("Arduino 연결 해제")
