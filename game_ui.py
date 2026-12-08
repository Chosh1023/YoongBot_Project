"""YoongBot: independent levels and Arduino conveyor integration. See README."""
import csv
import math
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QObject, QRectF, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPainterPath, QPalette, QPixmap, QShortcut
from PyQt6.QtNetwork import QAbstractSocket, QTcpSocket
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from bgm import GameSound
from hud import GOLD as HUD_GOLD, HudBar, StageOverlay
from screens import LobbyScreen, ResultScreen, TitleScreen, make_avatar
from teleop import PERIOD_S as TELEOP_PERIOD_S, STALE_S, Teleop
from game_state import GameState
from conveyor_controller import ConveyorController

# ---------------------------------------------------------
# server.py / client.py 와 반드시 같아야 하는 값
# ---------------------------------------------------------
DEFAULT_SERVER_IP = "192.168.137.50"
SOCKET_PORT = 20000                     # server.py SOCKET_PORT
ACCESS_KEY = "KW_QUIZ3_CHANGE_ME"       # server.py / client.py / DRL 의 ACCESS_KEY

# ---------------------------------------------------------
# 게임 설정
# ---------------------------------------------------------
PLAYERS = ("A", "B")
STAGES = 3
# 라운드(단계)별 설정. 컨베이어 속도에 맞춰 조절한다
STAGE_ROBOT_RATE = (0.7, 0.85, 1.0)     # 로봇 조종 속도 비율 0.1~1.0 (최고 속도는 dart_studio.py 가 정한다)
HANDOVER_S = 3.0                        # 교대 직후 이 시간 동안은 손 흔들기를 받지 않는다
PLAY_TIME_S = 100                       # 한 차례 제한 시간(초). 지나면 TIME OVER 로 실패 처리
COUNTDOWN_WARN_S = 10                   # 남은 시간이 이만큼이면 화면에 큰 숫자 + 삑 소리
ADMIN_PIN = ""              # 비워 두면 비밀번호 없이 관리자 모드. 예: "1234"
# 로봇 담당자와 정한 서버 명령 (server.py on_ui 가 아는 명령이어야 한다).
#   지금 server.py 가 받는 명령 : START,1  START,2  START,5A  START,5B
#   게임용 명령을 새로 만들면 (예: START,GAME1) 여기만 바꾸면 된다. 비우면 로봇 버튼 비활성.
ROBOT_COMMAND = ""
ROBOT_COMMAND_PER_STAGE = {}            # 단계마다 다른 명령이면 {1: "START,5A", 2: ..., 3: ...}
RESULT_CSV = Path(__file__).with_name("game_results.csv")

# 카메라 (손 모션 플레이어 화면)
# "gesture" = 팀 손 인식 모듈(gesture_input.py, MediaPipe) 로 카메라 0번을 열어 인식 화면을 보여 준다 ("gesture:1" = 1번)
CAMERA_SOURCE = "gesture"                   # 기본 소스 : gesture / 웹캠 번호 / 스트림 주소 / "test"
CAMERA_CHOICES = ["gesture", "gesture:1", "0", "1", "test"]    # 목록 (직접 입력도 가능)
CAMERA_MIRROR = True                        # 거울처럼 좌우 반전 (사람이 보기 편하다. 표시만 바뀐다)
CAMERA_AUTOSTART = True                     # 프로그램 시작하면 바로 카메라 켜기
CAMERA_FPS = 30

SHOW_TITLE_SCREEN = True                    # 단독 실행 때 시작 화면 -> 플레이어 입장 -> 게임 -> 결과 화면 순서로 진행
RESULT_DELAY_MS = 1500                      # 게임이 끝나고 결과 화면으로 넘어가기까지 (팡파르를 먼저 듣는다)

PLAYER_COLOR = {"A": "#2F6FED", "B": "#E8590C"}
PLAYER_SOFT = {"A": "#E7EEFD", "B": "#FDEEE4"}
PLAYER_LIGHT = {"A": "#7AA7FF", "B": "#FF9A5C"}      # 어두운 배경 위 글자 / 테두리용 밝은 색
BG_GRADIENT = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #141A33, stop:1 #2B1846)"


# =========================================================
# 게임 상태 (Qt 없이 테스트 가능한 순수 로직)
# =========================================================
class ServerLink(QObject):
    line_received = pyqtSignal(str)
    link_changed = pyqtSignal(bool, str)        # 인증 완료 여부, 설명

    def __init__(self, parent=None):
        super().__init__(parent)
        self.socket = QTcpSocket(self)
        self.socket.connected.connect(self._on_connected)
        self.socket.readyRead.connect(self._on_ready_read)
        self.socket.disconnected.connect(self._on_disconnected)
        self.socket.errorOccurred.connect(self._on_error)
        self.buffer = ""
        self.ready = False
        self.ping = QTimer(self)
        self.ping.setInterval(5000)
        self.ping.timeout.connect(lambda: self.send("PING"))

    @property
    def idle(self):
        return self.socket.state() == QAbstractSocket.SocketState.UnconnectedState

    def open(self, host, port=SOCKET_PORT):
        self.buffer = ""
        self.socket.connectToHost(host, port)

    def close(self):
        self.socket.abort()
        self._on_disconnected()

    def send(self, line):
        if not self.ready:
            return False
        return self.socket.write((line + "\n").encode("utf-8")) > 0

    def _on_connected(self):
        self.socket.write(f"ROLE,UI,{ACCESS_KEY}\n".encode("utf-8"))

    def _on_ready_read(self):
        self.buffer += bytes(self.socket.readAll()).decode("utf-8", errors="replace")
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            line = line.strip()
            if not line:
                continue
            if line == "HELLO,OK":
                self.ready = True
                self.ping.start()
                self.link_changed.emit(True, "서버 연결됨")
            elif line == "ERROR,UI_ALREADY_CONNECTED":
                self.link_changed.emit(False, "거절: 다른 UI(client.py)가 이미 연결됨")
            elif line == "ERROR,AUTH":
                self.link_changed.emit(False, "거절: ACCESS_KEY 불일치")
            if line != "PONG":
                self.line_received.emit(line)

    def _on_error(self, _error):
        if not self.ready:
            self.link_changed.emit(False, "연결 실패: " + self.socket.errorString())

    def _on_disconnected(self):
        was_ready, self.ready = self.ready, False
        self.ping.stop()
        if was_ready:
            self.link_changed.emit(False, "서버 연결 끊김")


# =========================================================
# 카메라 (손 모션 플레이어 모습)
# =========================================================
class TestPattern:
    """카메라 없이 화면 / 테스트용 영상 (움직이는 손 모양 점). cv2.VideoCapture 와 같은 사용법"""

    def __init__(self, size=(640, 480)):
        import numpy as np
        self.np = np
        self.w, self.h = size
        self.t0 = time.monotonic()

    def isOpened(self):
        return True

    def read(self):
        import cv2
        np, w, h = self.np, self.w, self.h
        t = time.monotonic() - self.t0
        img = np.zeros((h, w, 3), np.uint8)
        img[:] = (58, 46, 40)
        for x in range(0, w, 40):
            cv2.line(img, (x, 0), (x, h), (72, 60, 54), 1)
        for y in range(0, h, 40):
            cv2.line(img, (0, y), (w, y), (72, 60, 54), 1)
        cx = int(w / 2 + w * 0.3 * math.sin(t * 1.3))
        cy = int(h / 2 + h * 0.25 * math.sin(t * 2.1))
        cv2.circle(img, (cx, cy), 46, (150, 190, 235), -1)                  # 손바닥
        for i, ang in enumerate((-60, -30, 0, 30, 60)):                     # 손가락
            a = math.radians(ang - 90)
            tip = (int(cx + 82 * math.cos(a)), int(cy + 82 * math.sin(a)))
            cv2.line(img, (cx, cy), tip, (150, 190, 235), 16 if i else 20)
            cv2.circle(img, tip, 6, (60, 200, 90), -1)
        cv2.putText(img, "TEST PATTERN", (16, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (220, 220, 220), 2)
        return True, img

    def release(self):
        pass


def open_camera(source):
    """'0' -> 웹캠 0번, 'test' -> 테스트 화면, 그 밖 -> 스트림 주소 / 파일"""
    import cv2
    source = str(source).strip()
    if source.lower() == "test":
        return TestPattern()
    if source.isdigit():
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY   # Windows 에서 빨리 열린다
        return cv2.VideoCapture(int(source), backend)
    return cv2.VideoCapture(source)


class CameraWorker(QThread):
    frame_ready = pyqtSignal(QImage)
    status = pyqtSignal(str, bool)          # 설명, 동작 중 여부
    fps_changed = pyqtSignal(float)

    def __init__(self, source, mirror=CAMERA_MIRROR, parent=None):
        super().__init__(parent)
        self.source = source
        self.mirror = mirror
        self.running = True

    def stop(self):
        self.running = False

    def run(self):
        try:
            import cv2
        except ImportError:
            self.status.emit("opencv-python 미설치 (pip install opencv-python)", False)
            return
        self.status.emit(f"카메라 여는 중 ({self.source})", False)
        cap = open_camera(self.source)
        if cap is None or not cap.isOpened():
            self.status.emit(f"카메라 열기 실패: {self.source}  (번호 / 다른 프로그램 사용 중인지 확인)", False)
            return
        self.status.emit(f"카메라 동작 중 ({self.source})", True)
        fails, frames, t_fps = 0, 0, time.monotonic()
        period = 1.0 / CAMERA_FPS
        try:
            while self.running:
                t = time.monotonic()
                ok, frame = cap.read()
                if not ok or frame is None:
                    fails += 1
                    if fails > 50:
                        self.status.emit("영상이 끊겼습니다 - 다시 켜 주세요", False)
                        return
                    self.msleep(20)
                    continue
                fails = 0
                if self.mirror:
                    frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                h, w, _ = rgb.shape
                self.frame_ready.emit(QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy())
                frames += 1
                if t - t_fps >= 1.0:
                    self.fps_changed.emit(frames / (t - t_fps))
                    frames, t_fps = 0, t
                rest = period - (time.monotonic() - t)
                if rest > 0:
                    self.msleep(int(rest * 1000))
        finally:
            cap.release()
        self.status.emit("카메라 꺼짐", False)


GESTURE_KO = {"FIST": "주먹", "OPEN": "보자기", "NONE": "-"}
DIRECTION_KO = {"LEFT": "◀ 왼쪽", "RIGHT": "오른쪽 ▶", "UP": "▲ 위", "DOWN": "▼ 아래",
                "FORWARD": "앞으로 (1)", "BACKWARD": "뒤로 (2)"}


def gesture_text(st):
    """GestureState -> '보자기 · 오른쪽 ▶ (속도 0.42)' 같은 한 줄 설명"""
    if st is None or not st.hand:
        return "손 없음"
    shape = GESTURE_KO.get(st.gesture, st.gesture)
    if not st.armed:
        lock = f"준비 {int(st.arm_progress * 100)}%" if st.arm_progress > 0 else "잠금 (손을 1초 가만히)"
        return f"{shape} · {lock}"
    direction = next((d for d in (st.move, st.lift, st.depth) if d != "STOP"), "STOP")
    if direction in DIRECTION_KO:
        return f"{shape} · {DIRECTION_KO[direction]} (속도 {st.speed:.2f})"
    return f"{shape} · 이동 가능"


def parse_gesture_source(source):
    """'gesture' -> 0, 'gesture:1' -> 1, 그 밖 -> None"""
    s = str(source).strip().lower()
    if s == "gesture":
        return 0
    if s.startswith("gesture:") and s[8:].isdigit():
        return int(s[8:])
    return None


class GestureWorker(QThread):
    """팀 손 인식 모듈(gesture_input.GestureInput)의 영상 / 상태를 UI 로 가져온다.
    - gi 를 넘기지 않으면 이 UI 가 GestureInput(show_window=False) 을 직접 켜고 끈다.
    - gi 를 넘기면 (로봇 제어 코드가 만든 것) 화면만 보여 주고 켜고 끄지 않는다.
    이벤트는 on_event 콜백을 이어 붙여서 받는다. get_event() 큐는 로봇 제어 코드 몫이라 건드리지 않는다."""
    frame_ready = pyqtSignal(QImage)
    status = pyqtSignal(str, bool)
    fps_changed = pyqtSignal(float)
    gesture_state = pyqtSignal(object)          # GestureState
    gesture_event = pyqtSignal(str)             # "GRIP" / "UNGRIP"

    def __init__(self, camera_index=0, gi=None, parent=None):
        super().__init__(parent)
        self.camera_index = camera_index
        self.gi = gi
        self.owned = gi is None
        self.running = True
        self.mirror = False                     # gesture_input 이 이미 거울 모드로 그린다

    def stop(self):
        self.running = False

    def run(self):
        import queue as _queue
        try:
            import gesture_input as gm
        except Exception as exc:
            self.status.emit("손 인식 모듈을 불러오지 못함 - gesture_input.py 를 같은 폴더에 두고 "
                             f"pip install mediapipe ({type(exc).__name__}: {exc})", False)
            return
        try:
            import cv2
        except ImportError:
            self.status.emit("opencv-python 미설치 (pip install opencv-python)", False)
            return
        gi = self.gi
        if self.owned:
            self.status.emit(f"손 인식 준비 중 (모델 / 카메라 {self.camera_index}번 여는 중)", False)
            gi = self.gi = gm.GestureInput(camera_index=self.camera_index, show_window=False)
        events = _queue.Queue()
        prev_cb = gi.on_event

        def chained(event, state):
            events.put(event)
            if prev_cb:
                prev_cb(event, state)
        gi.on_event = chained
        try:
            if self.owned:
                try:
                    gi.start()
                except Exception as exc:
                    self.status.emit(f"손 인식 시작 실패: {exc}", False)
                    return
            self.status.emit("손 인식 카메라 동작 중" + ("" if self.owned else " (로봇 제어 코드 카메라)"), True)
            last_ts, last_desc, t_fps = None, None, 0.0
            seen = False
            while self.running:
                if gi.running:
                    seen = True
                elif self.owned or seen:
                    break                                   # 카메라 스레드가 끝남 (오류 / 종료)
                st = gi.get_state()
                if st.timestamp != last_ts:
                    last_ts = st.timestamp
                    frame = gi.get_frame()
                    if frame is not None:
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        h, w, _ = rgb.shape
                        self.frame_ready.emit(QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy())
                    desc = (st.hand, st.gesture, st.armed, st.move, st.lift, st.depth,
                            round(st.arm_progress, 1), round(st.speed, 2))
                    if desc != last_desc:
                        last_desc = desc
                        self.gesture_state.emit(st)
                    if time.monotonic() - t_fps >= 1.0 and st.fps:
                        t_fps = time.monotonic()
                        self.fps_changed.emit(st.fps)
                while not events.empty():
                    self.gesture_event.emit(events.get())
                self.msleep(int(1000 / CAMERA_FPS))
        finally:
            if gi.on_event is chained:
                gi.on_event = prev_cb
            if self.owned:
                gi.stop()
        if gi.error:
            self.status.emit(f"손 인식 오류: {gi.error}", False)
        else:
            self.status.emit("카메라 꺼짐", False)


class VideoView(QWidget):
    """비율을 유지하며 영상을 그리는 화면. 영상이 없으면 안내 문구"""

    def __init__(self, placeholder="카메라 꺼짐", parent=None):
        super().__init__(parent)
        self.image = None
        self.placeholder = placeholder
        self.overlay = ""
        self.overlay_y = 0.0                    # 영상 높이 대비 위치 (손 인식 화면은 위쪽 상태 바 아래로 내린다)
        self.hud = None                         # hud.StageOverlay (네온 테두리 / 안내 / 큰 글자 연출)
        self.setMinimumSize(320, 240)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_image(self, image):
        self.image = image
        self.update()

    def clear(self, text=None):
        self.image = None
        if text:
            self.placeholder = text
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 18, 18)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor("#0D1020"))
        if self.image is None or self.image.isNull():
            p.setPen(QColor("#9AA3AD"))
            f = p.font(); f.setPointSize(13); p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.placeholder)
            if self.hud:
                self.hud.paint(p, QRectF(self.rect()), self.rect())
            return
        iw, ih = self.image.width(), self.image.height()
        s = min(self.width() / iw, self.height() / ih)
        w, h = iw * s, ih * s
        target = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        p.drawImage(target, self.image)
        if self.overlay:                        # 왼쪽 위 : 지금 조작하는 플레이어
            f = p.font(); f.setPointSize(12); f.setBold(True); p.setFont(f)
            fm = p.fontMetrics()
            r = QRectF(target.left() + 12, target.top() + 12 + target.height() * self.overlay_y,
                       fm.horizontalAdvance(self.overlay) + 24, fm.height() + 14)
            p.fillRect(r, QColor(0, 0, 0, 150))
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.overlay)
        if self.hud:
            self.hud.paint(p, target, self.rect())


class CameraPanel(QGroupBox):
    """카메라 화면 + 소스 선택 / 켜기 / 반전"""
    frame_ready = pyqtSignal(QImage)
    camera_state = pyqtSignal(bool)
    gesture_event = pyqtSignal(str)             # 손 인식 소스일 때 "GRIP" / "UNGRIP"
    gesture_changed = pyqtSignal(object)        # 손 인식 소스일 때 GestureState

    def __init__(self, parent=None):
        super().__init__("손 모션 카메라", parent)
        self.worker = None
        self.running = False
        lay = QVBoxLayout(self)
        lay.setSpacing(8)
        self.view = VideoView()
        lay.addWidget(self.view, 1)
        self.controls = QWidget()                   # 소스 / 반전 / 켜기 (게임 화면에서는 ⚙ 설정을 열 때만 보인다)
        row = QHBoxLayout(self.controls)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QLabel("소스"))
        self.source = QComboBox()
        self.source.setEditable(True)
        self.source.addItems(CAMERA_CHOICES)
        self.source.setCurrentText(CAMERA_SOURCE)
        self.source.setMinimumWidth(110)
        self.source.setToolTip("gesture = 팀 손 인식 모듈(gesture_input.py) 카메라 0번, gesture:1 = 1번\n"
                               "웹캠 번호(0, 1 ...) / 스트림 주소(http://, rtsp://) / 동영상 파일 / test")
        self.source.currentTextChanged.connect(lambda _: self._refresh())
        row.addWidget(self.source, 1)
        self.chk_mirror = QCheckBox("좌우 반전")
        self.chk_mirror.setChecked(CAMERA_MIRROR)
        self.chk_mirror.toggled.connect(self._mirror_changed)
        row.addWidget(self.chk_mirror)
        self.btn_toggle = QPushButton("카메라 켜기")
        self.btn_toggle.clicked.connect(self.toggle)
        row.addWidget(self.btn_toggle)
        lay.addWidget(self.controls)
        self.lbl_gesture = QLabel()
        self.lbl_gesture.setStyleSheet("font-size:15px; font-weight:700; color:#E6E8F0;")
        lay.addWidget(self.lbl_gesture)
        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet("color:#8A90A6; font-size:12px;")
        lay.addWidget(self.lbl_status)
        self.gesture_state = None
        self.fps = 0.0
        self.status_text = "카메라 꺼짐"
        self._refresh()

    def toggle(self):
        self.stop() if self.worker else self.start()

    def start(self, source=None):
        self.stop()
        if source is not None:
            self.source.setCurrentText(str(source))
        text = self.source.currentText().strip() or "0"
        index = parse_gesture_source(text)
        if index is not None:
            self._use_worker(GestureWorker(camera_index=index))
        else:
            self._use_worker(CameraWorker(text, self.chk_mirror.isChecked()))

    def attach_gesture(self, gi):
        """로봇 제어 코드가 만든 GestureInput 을 화면에만 연결 (켜고 끄는 것은 로봇 제어 코드가 한다)"""
        self.stop()
        self._use_worker(GestureWorker(gi=gi))

    @property
    def gesture(self):
        """지금 화면에 쓰는 GestureInput (손 인식 소스가 아니면 None). 같은 프로그램의 로봇 제어 코드가 써도 된다"""
        return self.worker.gi if isinstance(self.worker, GestureWorker) else None

    def _use_worker(self, worker):
        self.worker = worker
        self.fps = 0.0
        self.gesture_state = None
        if isinstance(worker, GestureWorker):
            worker.gesture_state.connect(self._on_gesture_state)
            worker.gesture_event.connect(self._on_gesture_event)
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.status.connect(self._on_status)
        self.worker.fps_changed.connect(self._on_fps)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()
        self._refresh()

    def stop(self):
        old, self.worker = self.worker, None
        if old is not None:
            old.stop()
            old.wait(6000)                              # 손 인식은 카메라 스레드 정리에 최대 3초
        self.running = False
        self.gesture_state = None
        self.status_text = "카메라 꺼짐"
        self.view.clear("카메라 꺼짐")
        self._refresh()

    def _on_finished(self):
        if self.sender() is self.worker:                # 스스로 멈춘 경우 (열기 실패 / 끊김)
            self.worker = None
            self.running = False
            self.view.clear(self.status_text)
            self._refresh()

    def _mirror_changed(self, on):
        if self.worker:
            self.worker.mirror = on

    def _on_frame(self, image):
        if self.sender() is not self.worker:
            return
        self.view.set_image(image)
        self.frame_ready.emit(image)

    def _on_status(self, text, running):
        if self.worker is not None and self.sender() is not self.worker:
            return                                      # 이전 카메라 스레드가 늦게 보낸 상태
        self.status_text = text
        self.running = running and self.worker is not None
        self._refresh()

    def _on_gesture_state(self, st):
        if self.sender() is self.worker:
            self.gesture_state = st
            self.gesture_changed.emit(st)
            self._refresh()

    def _on_gesture_event(self, event):
        if self.sender() is self.worker:
            self.gesture_event.emit(event)

    def _on_fps(self, fps):
        self.fps = fps
        self._refresh()

    def _refresh(self):
        on = self.worker is not None
        self.btn_toggle.setText("카메라 끄기" if on else "카메라 켜기")
        self.source.setEnabled(not on)
        gesture_src = (isinstance(self.worker, GestureWorker) if on
                       else parse_gesture_source(self.source.currentText()) is not None)
        self.chk_mirror.setEnabled(not gesture_src)         # 손 인식 화면은 모듈이 이미 거울 모드로 그린다
        self.chk_mirror.setToolTip("손 인식 소스는 gesture_input.MIRROR 설정을 따릅니다" if gesture_src else "")
        self.lbl_gesture.setVisible(isinstance(self.worker, GestureWorker))
        self.lbl_gesture.setText("손 제스처 · " + gesture_text(self.gesture_state))
        dot = "#1F9D55" if self.running else ("#E0A800" if on else "#C0392B")
        fps = f" · {self.fps:.0f} fps" if self.running and self.fps else ""
        self.lbl_status.setText(f"<span style='color:{dot}'>●</span> {self.status_text}{fps}")
        self.camera_state.emit(self.running)


# =========================================================
# 화면 조각
# =========================================================
class TurnBanner(QLabel):
    """'1단계 · 플레이어 A 차례' 큰 글씨 배너"""

    def __init__(self, scale=1.0, parent=None):
        super().__init__(parent)
        self.scale = scale
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumHeight(int(96 * scale))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def render_state(self, game, status=""):
        if game.finished:
            color, text = GOLD, "🏆  게임 종료 · " + game.result_text()
        else:
            color = PLAYER_COLOR.get(game.player, "#444")
            text = f"{game.stage}단계  ·  {game.names[game.player]} 차례"
            url = getattr(game, "photo_urls", {}).get(game.player)
            if url:
                size = int(64 * self.scale)
                text = f"<img src='{url}' width={size} height={size} style='vertical-align:middle'>&nbsp;&nbsp;" + text
            if status:
                text += f"<br><small>{status}</small>"
        if text == self.text() and color == getattr(self, "color", None):
            return
        self.color = color
        self.setText(text)
        dark = QColor(color).darker(150).name()
        fg = "#1B1B1B" if game.finished else "white"
        self.setStyleSheet(
            f"background:qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {dark}, stop:0.5 {color}, stop:1 {dark});"
            f"color:{fg}; border-radius:{int(18 * self.scale)}px;"
            f"font-size:{int(34 * self.scale)}px; font-weight:800; padding:{int(10 * self.scale)}px;"
        )


LEVEL_SPEED = (500, 900, 1300)              # 단계별 컨베이어 속도 (STEP/s, 표시용)
GOLD = "#FFC83D"


def rgba(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


class ScoreCard(QFrame):
    """플레이어 한 명 : 사진 · 이름 · 상태 / 큰 점수 / 단계 3칸 진행 막대"""

    def __init__(self, player, stages, scale=1.0, parent=None):
        super().__init__(parent)
        self.player, self.scale = player, scale
        self.setObjectName("scoreCard")
        self._avatar_key = None
        s = lambda v: int(v * scale)
        col = QVBoxLayout(self)
        col.setContentsMargins(s(16), s(14), s(16), s(16))
        col.setSpacing(s(12))
        top = QHBoxLayout()
        top.setSpacing(s(12))
        self.avatar = QLabel()
        self.avatar.setFixedSize(s(52), s(52))
        top.addWidget(self.avatar)
        info = QVBoxLayout()
        info.setSpacing(s(2))
        self.name = QLabel()
        self.name.setStyleSheet(f"font-size:{s(19)}px; font-weight:800; color:white; background:transparent;")
        self.caption = QLabel()
        info.addWidget(self.name)
        info.addWidget(self.caption)
        top.addLayout(info, 1)
        self.score = QLabel()
        self.score.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.score)
        col.addLayout(top)
        bar = QHBoxLayout()
        bar.setSpacing(s(6))
        self.steps = []
        for i in range(stages):
            lab = QLabel()
            lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lab.setFixedHeight(s(32))
            bar.addWidget(lab, 1)
            self.steps.append(lab)
        col.addLayout(bar)

    def render(self, g):
        p, s = self.player, lambda v: int(v * self.scale)
        color = PLAYER_COLOR.get(p, "#555")
        light = PLAYER_LIGHT.get(p, "#CCCCCC")
        current = p == g.player and not g.finished
        winner = p == g.winner
        accent = GOLD if winner else light

        photo = getattr(g, "photos", {}).get(p)
        key = (id(photo), g.names[p], accent)
        if key != self._avatar_key:                 # 사진 / 이름이 바뀔 때만 다시 그린다
            self._avatar_key = key
            img = make_avatar(photo, s(52) * 2, accent, placeholder=g.names[p][:1] or p)
            self.avatar.setPixmap(QPixmap.fromImage(img).scaled(
                s(52), s(52), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

        self.name.setText(g.names[p])
        level = g.level(p)
        if winner:
            cap, cap_color = "🏆 우승!", GOLD
        elif current:
            cap, cap_color = f"● 지금 차례 · {level}단계", light
        else:
            cap, cap_color = f"다음 {level}단계 · {LEVEL_SPEED[level - 1]} STEP/s", "#8A90A6"
        self.caption.setText(cap)
        self.caption.setStyleSheet(f"font-size:{s(13)}px; font-weight:700; color:{cap_color}; background:transparent;")
        self.score.setText(f"<span style='font-size:{s(36)}px; font-weight:900; color:{accent};'>{g.total(p)}</span>"
                           f"<span style='font-size:{s(16)}px; font-weight:700; color:#6B7186;'> / {g.stages}</span>")
        self.score.setStyleSheet("background:transparent;")

        for i, lab in enumerate(self.steps):
            n = i + 1
            if g.scores[p][i]:                       # 통과
                text, style = f"✓ {n}단계", f"background:{GOLD if winner else color}; color:{'#1B1B1B' if winner else 'white'}; border:none;"
            elif n == level and not winner and not g.finished:   # 도전 중
                text, style = f"▶ {n}단계", f"background:{rgba(color, 0.15)}; color:{light}; border:2px solid {light};"
            else:                                    # 아직
                text, style = f"{n}단계", "background:rgba(255,255,255,0.06); color:#5D6378; border:none;"
            lab.setText(text)
            lab.setStyleSheet(style + f"border-radius:{s(9)}px; font-size:{s(13)}px; font-weight:800;")

        if winner:
            frame = f"background:{rgba(GOLD, 0.14)}; border:2px solid {GOLD};"
        elif current:
            frame = f"background:{rgba(color, 0.20)}; border:2px solid {light};"
        else:
            frame = "background:rgba(255,255,255,0.05); border:1px solid rgba(255,255,255,0.10);"
        self.setStyleSheet(f"QFrame#scoreCard {{ {frame} border-radius:{s(16)}px; }}")


class ScoreBoard(QWidget):
    """플레이어 카드 나란히"""

    def __init__(self, game, scale=1.0, parent=None):
        super().__init__(parent)
        self.game, self.scale = game, scale
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(int(10 * scale))
        self.cards = {}
        for p in game.players:
            self.cards[p] = ScoreCard(p, game.stages, scale)
            layout.addWidget(self.cards[p], 1)

    def refresh(self):
        for card in self.cards.values():
            card.render(self.game)


GAME_STYLE = f"""
QWidget#gamePanel {{ background:{BG_GRADIENT}; }}
QDialog {{ background:#1E2340; }}
QLabel {{ color:#E6E8F0; background:transparent; }}
QLabel#title {{ color:{GOLD}; font-size:20px; font-weight:900; font-style:italic; letter-spacing:3px; }}
QLabel#chip {{ background:rgba(255,255,255,0.07); border:1px solid rgba(255,255,255,0.10); border-radius:13px;
               padding:4px 12px; font-size:13px; font-weight:600; color:#C9CEDA; }}
QLabel#hint {{ color:#C9CEDA; font-size:16px; font-weight:700; padding:2px; }}
QFrame#drawer {{ background:rgba(0,0,0,0.25); border:1px solid rgba(255,255,255,0.10); border-radius:14px; }}
QGroupBox {{ border:none; margin:0; padding:0; background:transparent; }}
QLineEdit, QComboBox {{ background:rgba(255,255,255,0.08); color:white; border:1px solid rgba(255,255,255,0.18);
                        border-radius:8px; padding:5px 8px; font-size:13px; }}
QComboBox QAbstractItemView {{ background:#1E2340; color:white; selection-background-color:#3B4470; }}
QCheckBox {{ color:#C9CEDA; font-size:13px; }}
QPushButton {{ background:rgba(255,255,255,0.08); color:#E6E8F0; border:1px solid rgba(255,255,255,0.18);
               border-radius:10px; padding:8px 14px; font-size:14px; font-weight:700; }}
QPushButton:hover {{ background:rgba(255,255,255,0.16); }}
QPushButton:checked {{ background:{GOLD}; color:#1B1B1B; border-color:{GOLD}; }}
QPushButton:disabled {{ background:rgba(255,255,255,0.03); color:rgba(255,255,255,0.28); border-color:rgba(255,255,255,0.07); }}
QPushButton#start, QPushButton#success, QPushButton#failure, QPushButton#stop {{
    border:none; border-radius:20px; font-size:26px; font-weight:900; padding:14px 34px; min-height:44px; }}
QPushButton#start {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FFE08A, stop:1 #F5A524); color:#2B1A00;
    border-bottom:7px solid #A86B0C; min-width:300px; }}
QPushButton#start:hover {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FFF0B8, stop:1 #FFB838); }}
QPushButton#success {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #6EE7A0, stop:1 #16A34A); color:white;
    border-bottom:7px solid #0E6B32; min-width:200px; }}
QPushButton#success:hover {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #9AF0BE, stop:1 #22C55E); }}
QPushButton#failure {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FCA5A5, stop:1 #DC2626); color:white;
    border-bottom:7px solid #8B1A1A; min-width:200px; }}
QPushButton#failure:hover {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #FECACA, stop:1 #EF4444); }}
QPushButton#stop {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #4B5170, stop:1 #2A2F4A); color:#FCA5A5;
    border-bottom:7px solid #161A2E; font-size:20px; min-width:120px; }}
QPushButton#start:pressed, QPushButton#success:pressed, QPushButton#failure:pressed, QPushButton#stop:pressed {{
    border-bottom-width:2px; margin-top:5px; }}
QPushButton#start:disabled, QPushButton#success:disabled, QPushButton#failure:disabled, QPushButton#stop:disabled {{
    background:rgba(255,255,255,0.06); color:rgba(255,255,255,0.25); border-bottom:7px solid rgba(0,0,0,0.35); }}
QLabel#keys {{ color:#6B7186; font-size:12px; }}
QPlainTextEdit {{ background:rgba(0,0,0,0.28); color:#9AA1B5; border:1px solid rgba(255,255,255,0.08);
                  border-radius:12px; padding:6px; font-size:12px; }}
"""


class GamePanel(QWidget):
    changed = pyqtSignal()

    def __init__(self, send=None, game=None, parent=None):
        super().__init__(parent)
        self.send = send
        self.game = game or GameState()
        self.server_ok = self.robot_ok = False
        self.robot_text = '대기'
        self.spectator = None
        self.phase = 'idle'
        self.home_known = False
        self.zero_pending = False
        self.deadline = 0.0
        self.wave_after = 0.0
        self.wave_clear = False
        self.last_stamp = None
        self.active_level = None
        self.teleop = Teleop(lambda line: bool(self.send and self.send(line)))
        self.conveyor = ConveyorController(self)
        self.teleop_timer = QTimer(self)
        self.teleop_timer.setInterval(int(TELEOP_PERIOD_S * 1000))
        self.teleop_timer.timeout.connect(self._teleop_tick)
        self.flow_timer = QTimer(self)
        self.flow_timer.setInterval(100)
        self.flow_timer.timeout.connect(self._flow_tick)
        self.sound = GameSound(self)
        self._sound_key = None
        self._photo_dir = None
        self._photo_count = 0
        if not hasattr(self.game, 'photos'):        # 입장 화면에서 찍은 사진 (QImage) / 배너·점수판에 넣을 파일 주소
            self.game.photos = {p: None for p in self.game.players}
            self.game.photo_urls = {p: '' for p in self.game.players}

        self.setObjectName('gamePanel')
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 16)
        root.setSpacing(12)

        # --- 위쪽 바 : (창 버튼) 제목 · 연결 상태 · 음악 / 관중 화면 / 설정 ---
        head = QHBoxLayout(); head.setSpacing(8)
        self.head_left = QHBoxLayout(); self.head_left.setSpacing(8)     # GameWindow 가 🏠 / 👥 버튼을 넣는다
        head.addLayout(self.head_left)
        title = QLabel('YOONGBOT'); title.setObjectName('title')
        head.addWidget(title); head.addSpacing(10)
        self.lbl_server, self.lbl_robot, self.lbl_conv = QLabel(), QLabel(), QLabel()
        for lab in (self.lbl_server,self.lbl_robot,self.lbl_conv):
            lab.setObjectName('chip'); head.addWidget(lab)
        head.addStretch(1)
        self.btn_sound = QPushButton('🔊 음악'); self.btn_sound.setCheckable(True)    # 눌림 = 음소거
        self.btn_sound.setEnabled(self.sound.available); self.btn_sound.toggled.connect(self.toggle_sound)
        head.addWidget(self.btn_sound)
        spectator = QPushButton('📺 관중 화면'); spectator.clicked.connect(self.open_spectator); head.addWidget(spectator)
        self.btn_settings = QPushButton('⚙ 설정'); self.btn_settings.setCheckable(True)
        self.btn_settings.toggled.connect(self.show_settings); head.addWidget(self.btn_settings)
        root.addLayout(head)

        # --- 설정 서랍 (평소에는 숨김) : 서버 / Arduino / HOME / 카메라 소스 ---
        self.settings = QFrame(); self.settings.setObjectName('drawer')
        drawer = QVBoxLayout(self.settings); drawer.setContentsMargins(14, 10, 14, 10); drawer.setSpacing(8)
        self.settings_extra = QVBoxLayout(); drawer.addLayout(self.settings_extra)      # GameWindow 가 서버 IP 줄을 넣는다
        bar = QHBoxLayout()
        bar.addWidget(QLabel('Arduino 포트'))
        self.port = QLineEdit('COM4'); self.port.setMaximumWidth(100); bar.addWidget(self.port)
        self.btn_connect = QPushButton('Arduino 연결'); self.btn_connect.clicked.connect(self._connect_conveyor); bar.addWidget(self.btn_connect)
        self.btn_zero = QPushButton('📍 HOME 위치 지정 (ZERO)'); self.btn_zero.clicked.connect(self._zero); bar.addWidget(self.btn_zero)
        bar.addStretch(1); drawer.addLayout(bar)
        self.settings.hide(); root.addWidget(self.settings)

        # --- 위쪽 HUD (격투 게임처럼) ---
        self.hud = HudBar()
        self.stage = StageOverlay()
        root.addWidget(self.hud)
        self.banner = TurnBanner()                  # 다른 코드 호환용 (화면에는 HUD 가 대신 보인다)
        self.board = ScoreBoard(self.game)
        for hidden in (self.banner, self.board):
            hidden.setParent(self); hidden.hide()

        # --- 가운데 무대 : 카메라 ---
        self.camera = CameraPanel(); self.camera.setTitle('')
        self.camera.controls.hide(); self.camera.lbl_status.hide()
        self.camera.view.hud = self.stage
        root.addWidget(self.camera, 1)

        # --- 아래 : 아케이드 버튼 ---
        bottom = QHBoxLayout(); bottom.setSpacing(16)
        self.btn_reset = QPushButton('↺ 새 게임'); self.btn_reset.clicked.connect(self.reset_game)
        bottom.addWidget(self.btn_reset)
        bottom.addStretch(1)
        self.btn_success = QPushButton('✓  성공  S'); self.btn_success.setObjectName('success')
        self.btn_start = QPushButton('▶   게임 시작'); self.btn_start.setObjectName('start')
        self.btn_stop = QPushButton('■  정지'); self.btn_stop.setObjectName('stop')
        self.btn_failure = QPushButton('✕  실패  F'); self.btn_failure.setObjectName('failure')
        self.btn_start.clicked.connect(self.start_game)
        self.btn_success.clicked.connect(lambda: self.submit_result(True))
        self.btn_failure.clicked.connect(lambda: self.submit_result(False))
        self.btn_stop.clicked.connect(lambda: self.stop_teleop('사용자 정지'))
        for b in (self.btn_success, self.btn_start, self.btn_stop, self.btn_failure):
            bottom.addWidget(b)
        self.result_row = self.btn_success          # 진행 중에만 보이는 버튼 묶음 (refresh 에서 같이 켜고 끈다)
        bottom.addStretch(1)
        self.lbl_keys = QLabel('⏎ 시작 · S 성공 · F 실패 · Esc 정지'); self.lbl_keys.setObjectName('keys')
        bottom.addWidget(self.lbl_keys)
        root.addLayout(bottom)

        # 기록 / 상태 글자는 ⚙ 설정 안에
        self.lbl_status = QLabel(); self.lbl_status.setObjectName('hint'); self.lbl_status.setWordWrap(True)
        drawer.addWidget(self.lbl_status)
        self.log_view = QPlainTextEdit(); self.log_view.setReadOnly(True); self.log_view.setMaximumBlockCount(500)
        self.log_view.setFixedHeight(130); drawer.addWidget(self.log_view)

        self._last_phase = self.phase
        self._last_history = 0
        self.play_end = 0.0                         # 이번 차례가 끝나는 시각 (monotonic)
        self._time_over = False
        self._last_beep = None
        self._play_started = None
        self.anim_timer = QTimer(self)              # 깜빡임 / 큰 글자 연출
        self.anim_timer.setInterval(40)
        self.anim_timer.timeout.connect(self._animate)
        self.anim_timer.start()

        # --- 단축키 : Esc 정지 / Enter 시작 / S 성공 / F 실패 ---
        esc = QShortcut(QKeySequence('Esc'), self); esc.setContext(Qt.ShortcutContext.WindowShortcut)
        esc.activated.connect(lambda: self.stop_teleop('Esc 정지'))
        for keys, btn in ((('Return', 'Enter'), self.btn_start), (('S',), self.btn_success), (('F',), self.btn_failure)):
            for k in keys:
                sc = QShortcut(QKeySequence(k), self); sc.setContext(Qt.ShortcutContext.WindowShortcut)
                sc.activated.connect(lambda b=btn: b.isEnabled() and b.click())
        for btn in (self.btn_start,self.btn_success,self.btn_failure,self.btn_zero,self.btn_stop,self.btn_sound,
                    self.btn_reset,self.btn_settings,spectator):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(GAME_STYLE)
        self.camera.camera_state.connect(self._on_camera_state)
        self.conveyor.line_received.connect(self._on_conveyor_line)
        self.conveyor.link_changed.connect(self._on_conveyor_link)
        if self.sound.error: self.log(self.sound.error)
        self.log('Arduino 연결 후 바구니를 실제 HOME 위치에 놓고 ZERO를 지정하세요.')
        self.refresh(); self.flow_timer.start()
        if CAMERA_AUTOSTART:
            self.camera.start()

    def log(self, text):
        self.log_view.appendPlainText(f'[{datetime.now():%H:%M:%S}] {text}')

    def _connect_conveyor(self):
        if self.conveyor.opened:
            if self.phase not in ('idle','finished','fault'):
                self.stop_teleop('Arduino 연결 해제 요청')
            self.conveyor.close()
        else:
            self.conveyor.open(self.port.text().strip())
        self.refresh()

    def _on_conveyor_link(self, ok, text):
        self.home_known = self.zero_pending = False
        self.log(text)
        if not ok and self.phase in ('ready','starting_robot','starting_belt','play','stopping_robot','returning'):
            self.stop_teleop('컨베이어 연결 장애')
        self.refresh()

    def _zero(self):
        if not self.conveyor.ready or self.phase not in ('idle','finished','fault') or self.zero_pending:
            return
        if QMessageBox.question(self, 'HOME 지정', '컨베이어와 로봇이 완전히 정지했고 바구니가 실제 HOME 표시에 있는지 확인했나요? ZERO는 물리적으로 이동시키지 않습니다.') != QMessageBox.StandardButton.Yes:
            return
        self.home_known = False
        self.zero_pending = True
        self.deadline = time.monotonic()+3
        if not self.conveyor.send('ZERO'):
            self.zero_pending = False
        self.refresh()

    def _on_conveyor_line(self, line):
        self.log('Arduino: '+line)
        if line.startswith('ERROR,'):
            self.stop_teleop(line)
        elif line == 'ZERO_OK' and self.zero_pending:
            self.zero_pending = False
            self.home_known = True
            if self.phase == 'fault':
                self.phase = 'idle'
        elif line == 'CONVEYOR START' and self.phase == 'starting_belt':
            self.phase = 'play'
            self.deadline = 0
            self.play_end = time.monotonic() + PLAY_TIME_S
            self._time_over = False
            self._last_beep = None
        elif line == 'HOME_DONE' and self.phase == 'returning':
            self.home_known = True
            if not self.game.home_done():
                self.stop_teleop('턴 결과 상태 오류')
                return
            self.active_level = None
            if self.game.finished:
                self.phase = 'finished'; self.save_result(); self.log(self.game.result_text())
            else:
                self._wait_ready(HANDOVER_S)
        elif line == 'STOPPED':
            self.home_known = False
            if self.phase not in ('idle','fault','finished'):
                self.stop_teleop('예기치 않은 컨베이어 정지')
        self.refresh()

    def set_server_connected(self, ok, text=''):
        self.server_ok = ok
        if not ok:
            self.robot_ok = False
            if self.phase not in ('idle','fault','finished'):
                self.stop_teleop('서버 연결 끊김')
        if text: self.log(text)
        self.refresh()

    def handle_server_line(self, line):
        parts = line.strip().split(',')
        event = parts[0]
        if line == 'HELLO,OK':
            self.server_ok = True
        elif event == 'ROBOT':
            self.robot_ok = parts[1:2] == ['CONNECTED']
            if not self.robot_ok and self.phase not in ('idle','fault','finished'):
                self.stop_teleop('로봇 연결 끊김')
        elif event == 'TELEOP' and len(parts)>1:
            self.teleop.on_robot_line(line)
            status = parts[1]; self.robot_text = status
            if status == 'READY' and self.phase == 'starting_robot':
                if not self.teleop.active:
                    self.stop_teleop('로봇 준비 상태 불일치'); return
                self.phase = 'starting_belt'; self.deadline = time.monotonic()+3
                self.home_known = False
                if not self.conveyor.send(f'START,{self.active_level}'):
                    self.stop_teleop('컨베이어 시작 전송 실패')
            elif status == 'OFF' and self.phase == 'stopping_robot':
                self.phase = 'returning'; self.deadline = time.monotonic()+25
                if not self.conveyor.send('RETURN'):
                    self.stop_teleop('복귀 요청 실패')
            elif status in ('OFF','BLOCKED') and self.phase in ('starting_robot','starting_belt','play'):
                self.stop_teleop('로봇 조종 중단: '+line)
            elif status == 'BLOCKED' and self.phase in ('stopping_robot','returning'):
                self.stop_teleop('로봇 중단 오류: '+line)
        elif event == 'ERROR':
            self.log('서버: '+line)
            if self.phase not in ('idle','fault','finished'):
                self.stop_teleop('서버 오류')
        elif event in ('LIMIT','GRIPPER_ON','GRIPPER_OFF','STATE','DONE','Q5DONE'):
            self.log('로봇: '+line)
        self.refresh()

    def teleop_block_reason(self):
        if self.game.finished: return '새 게임을 눌러 주세요.'
        if not (self.send and self.server_ok and self.robot_ok): return '서버 및 DART Studio 연결 필요'
        if not self.conveyor.ready or not self.home_known: return 'Arduino 연결 및 실제 HOME 지정 필요'
        gi = self.camera.gesture
        if not (self.camera.running and gi is not None and gi.running): return '손 인식 카메라 필요'
        return ''

    def start_game(self):
        if self.phase != 'idle' or self.teleop_block_reason(): return
        self._wait_ready()

    def _wait_ready(self, delay=0.0):
        self.phase = 'ready'
        self.wave_after = time.monotonic()+delay
        self.wave_clear = False
        self.last_stamp = None
        self.deadline = 0
        self.log(f'{self.game.names[self.game.player]} LEVEL {self.game.stage}: 손 흔들기 대기')
        self.refresh()

    def _begin_teleop(self):
        if self.phase != 'ready' or self.teleop_block_reason(): return
        self.active_level = self.game.stage
        self.phase = 'starting_robot'; self.deadline = time.monotonic()+60
        if not self.teleop.start(self.camera.gesture, STAGE_ROBOT_RATE[self.active_level-1]):
            self.stop_teleop('로봇 시작 실패'); return
        self.teleop_timer.start()
        self.refresh()

    def time_left(self):
        """이번 차례 남은 시간(초). 플레이 중이 아니면 None"""
        if self.phase != 'play' or not self.play_end:
            return None
        return max(0.0, self.play_end - time.monotonic())

    def _time_up(self):
        g = self.game
        self._time_over = True
        self.log(f'{g.names[g.player]} LEVEL {self.active_level}: 시간 초과 ({PLAY_TIME_S}초)')
        self.stage.toast('TIME OVER', '#F87171', f'{g.names[g.player]} · LEVEL {self.active_level}', duration=2.6)
        self.sound.sfx('timeover')
        self.submit_result(False)
        if self.phase == 'play':                    # 판정을 받을 수 없는 상태면 안전하게 정지
            self.stop_teleop('시간 초과')

    def _flow_tick(self):
        now = time.monotonic()
        left = self.time_left()
        if left is not None:
            if left <= 0:
                self._time_up(); return
            sec = int(left) + 1
            if sec <= COUNTDOWN_WARN_S and sec != self._last_beep:
                self._last_beep = sec
                self.sound.sfx('beep_high' if sec <= 3 else 'beep')
                self.stage.toast(str(sec), '#F87171' if sec <= 3 else HUD_GOLD, '서둘러요!', duration=0.95)
        if self.zero_pending and now > self.deadline:
            self.stop_teleop('ZERO 응답 시간 초과'); return
        if self.phase in ('starting_robot','starting_belt','stopping_robot','returning') and now > self.deadline:
            self.stop_teleop('동작 응답 시간 초과: '+self.phase); return
        if self.phase != 'ready' or now < self.wave_after: return
        if self.teleop_block_reason(): return
        gi = self.camera.gesture
        st = gi.get_state()
        if st.timestamp == self.last_stamp or now-st.timestamp > STALE_S: return
        self.last_stamp = st.timestamp
        # Accept only a new wave after handover, not a latched old wave.
        if not st.wave_start: self.wave_clear = True
        elif self.wave_clear:
            self.wave_clear = False
            self._begin_teleop()

    def _teleop_tick(self):
        gi = self.camera.gesture
        if gi is None or not gi.running:
            self.stop_teleop('카메라 연결 끊김'); return
        if self.phase in ('starting_robot','starting_belt','play'):
            # Preserve original Teleop heartbeat while moving to the start pose.
            # Once robot is READY but conveyor START is not yet acknowledged, send only STOP jog.
            if self.phase == 'starting_belt':
                if not (self.send and self.send('JOG,STOP,0')): self.stop_teleop('로봇 통신 오류')
            else:
                self.teleop.tick(gi)
            if not self.teleop.active: self.stop_teleop('로봇 제어 중단')

    def _on_camera_state(self, running):
        if not running and self.phase in ('ready','starting_robot','starting_belt','play','stopping_robot','returning'):
            self.stop_teleop('카메라 정지')
        self.refresh()

    def _stop_robot(self):
        self.teleop_timer.stop()
        if self.teleop.active:
            self.teleop.stop()   # existing team API sends TELEOP,OFF
        elif self.send and self.server_ok and self.robot_ok:
            self.send('TELEOP,OFF')
        gi = self.camera.gesture
        if gi is not None:
            gi.lock()

    def submit_result(self, success):
        if self.phase != 'play' or not self.teleop.ready or not self.game.submit_result(success): return
        self.phase = 'stopping_robot'; self.deadline = time.monotonic()+5
        self.log(f'{self.game.player} LEVEL {self.active_level}: '+('성공' if success else '실패')+' · 복귀 완료 후 확정')
        self._stop_robot()
        self.refresh()

    def stop_teleop(self, reason=''):
        # Set fault before I/O: disconnect signals may synchronously call back here.
        if self.phase == 'fault' and not self.zero_pending: return
        self.phase = 'fault'; self.deadline = 0; self.zero_pending = False
        self.home_known = False; self.active_level = None
        self.game.cancel_pending()
        self._stop_robot()
        if self.conveyor.ready: self.conveyor.send('STOP')
        if reason: self.log(reason+' · HOME 재확인 필요')
        self.refresh()

    def reset_game(self, checked=False):
        if self.phase not in ('idle','finished','fault') or self.zero_pending: return
        if QMessageBox.question(self,'새 게임','점수와 기록을 초기화할까요?') != QMessageBox.StandardButton.Yes: return
        self.new_game()

    def new_game(self):
        """확인 창 없이 점수 초기화 (조종 / 복귀 중이면 하지 않는다)"""
        if self.phase not in ('idle','finished','fault') or self.zero_pending: return False
        self.game.reset(); self.active_level = None
        self.phase = 'idle' if self.home_known else 'fault'
        self.refresh()
        return True

    def set_players(self, info):
        """입장 화면 결과 반영. info : {플레이어: (이름, 사진 QImage 또는 None)}
        사진은 배너 / 점수판 글자 속에 넣기 위해 동그랗게 잘라 임시 폴더에 저장한다 (프로그램을 닫으면 지운다)"""
        for p, (name, photo) in info.items():
            if p not in self.game.names: continue
            self.game.names[p] = name.strip() or f'플레이어 {p}'
            self.game.photos[p] = photo
            self.game.photo_urls[p] = ''
            if photo is not None and not photo.isNull():
                if self._photo_dir is None:
                    self._photo_dir = tempfile.mkdtemp(prefix='yoongbot_players_')
                self._photo_count += 1              # 파일 이름을 매번 바꿔 예전 사진이 캐시에서 나오지 않게
                path = Path(self._photo_dir) / f'{p}_{self._photo_count}.png'
                if make_avatar(photo, 128, PLAYER_COLOR.get(p, '#888')).save(str(path)):
                    self.game.photo_urls[p] = QUrl.fromLocalFile(str(path)).toString()
        self.log('플레이어 입장 : ' + ', '.join(self.game.names[p] for p in self.game.players))
        self.refresh()

    # ---------- 배경음악 ----------
    def _sync_sound(self):
        """한 턴 (로봇 출발 ~ HOME 복귀) 동안 단계별 배경음악, 게임이 끝나면 팡파르, 그 밖에는 조용히"""
        if self.phase in ('starting_robot','starting_belt','play','stopping_robot','returning'):
            key = ('play', self.game.turn)
        elif self.game.finished:
            key = ('finish',)
        else:
            key = None
        if key == self._sound_key: return
        self._sound_key = key
        if key is None: self.sound.stop()
        elif key[0] == 'play': self.sound.play(self.active_level or self.game.stage)
        else: self.sound.finish()

    def show_settings(self, on):
        self.settings.setVisible(on)
        self.camera.controls.setVisible(on)

    def toggle_sound(self, muted):
        self.sound.set_muted(muted)
        self.btn_sound.setText('🔇 음악' if muted else '🔊 음악')

    def status_line(self):
        msg = {'idle':'게임 시작 대기','ready':'손을 흔들어 주세요','starting_robot':'로봇 시작 위치 이동 중','starting_belt':'컨베이어 시작 확인 중','play':'조종 중 · 컨베이어 왕복','stopping_robot':'로봇 정지 확인 중','returning':'현재 왕복 완료 후 HOME 복귀 중','fault':'정지 / HOME 재설정 필요','finished':'게임 종료'}[self.phase]
        return msg, msg

    def refresh(self):
        self.board.refresh()
        status = self.status_line()[0]
        if self.phase == 'ready' and time.monotonic()<self.wave_after: status = '플레이어 교대 · 잠시 대기'
        self.banner.render_state(self.game,status)
        self._update_hud()
        def chip(ok, text, warn=False):
            dot = '#4ADE80' if ok and not warn else '#FBBF24' if ok else '#F87171'
            return f"<span style='color:{dot}'>●</span>&nbsp; {text}"
        self.lbl_server.setText(chip(self.server_ok, '서버'))
        self.lbl_robot.setText(chip(self.robot_ok, '로봇 ' + (self.robot_text if self.robot_ok else '미연결')))
        belt = 'RUNNING' if self.phase=='play' else 'RETURNING' if self.phase=='returning' else 'STOP 확인 중' if self.phase=='fault' else 'HOME / STOP' if self.home_known else 'HOME 미확인'
        self.lbl_conv.setText(chip(self.conveyor.ready, '컨베이어 ' + (belt if self.conveyor.ready else '미연결'),
                                   warn=not self.home_known))
        self.lbl_status.setText(status + (f' · {self.teleop_block_reason()}' if self.phase=='idle' and self.teleop_block_reason() else ''))
        self.btn_connect.setText('Arduino 해제' if self.conveyor.opened else 'Arduino 연결')
        self.port.setEnabled(not self.conveyor.opened)
        quiet = self.phase in ('idle','fault','finished')
        self.btn_zero.setEnabled(quiet and self.conveyor.ready and not self.zero_pending)
        self.btn_reset.setEnabled(quiet and not self.zero_pending)
        self.btn_start.setEnabled(self.phase=='idle' and not self.teleop_block_reason())
        result_ok = self.phase=='play' and self.teleop.ready and self.game.pending is None
        self.btn_success.setEnabled(result_ok); self.btn_failure.setEnabled(result_ok)
        waiting = self.phase in ('idle','fault','finished')
        self.btn_start.setVisible(waiting)
        for b in (self.btn_success, self.btn_stop, self.btn_failure):
            b.setVisible(not waiting)
        self.btn_stop.setEnabled(self.conveyor.opened or self.robot_ok)
        self._sync_sound()
        self.update_overlay(); self.changed.emit()
        if self.spectator: self.spectator.banner.render_state(self.game,status)

    def update_overlay(self):
        views = [self.camera.view] + ([self.spectator.video] if self.spectator else [])
        for v in views:
            v.overlay = ''                          # 플레이어 / 단계는 위쪽 HUD 와 무대 연출이 보여 준다
            v.hud = self.stage
            v.update()

    # ---------- HUD ----------
    def _hud_state(self):
        g, now = self.game, time.monotonic()
        players = []
        for p in g.players:
            current, winner = p == g.player and not g.finished, p == g.winner
            level = g.level(p)
            cap = ('🏆 WINNER' if winner else f'▶ 지금 차례 · LEVEL {level}' if current
                   else f'다음 LEVEL {level} · {LEVEL_SPEED[level - 1]} STEP/s')
            players.append(dict(id=p, name=g.names[p], photo=getattr(g, 'photos', {}).get(p),
                                color=PLAYER_COLOR.get(p, '#888'), light=PLAYER_LIGHT.get(p, '#ccc'),
                                accent=HUD_GOLD if winner else PLAYER_LIGHT.get(p, '#ccc'),
                                current=current, winner=winner, level=level, total=g.total(p),
                                stages=g.stages, scores=list(g.scores[p]), caption=cap))
        active = self.phase in ('starting_robot','starting_belt','play','stopping_robot','returning')
        left = self.time_left()
        if left is not None:
            sec = int(left + 0.999)
            center = f'LV{self.active_level or g.stage}  ·  {sec // 60:02d}:{sec % 60:02d}'
        elif active and self._time_over:
            center = 'TIME OVER'
        elif active and self._play_started:
            sec = int(now - self._play_started)
            center = f'LV{self.active_level or g.stage}  ·  {sec // 60:02d}:{sec % 60:02d}'
        elif g.finished:
            center = 'GAME SET'
        else:
            center = f'ROUND {len(g.history) + 1}  ·  LV{g.stage}'
        accent = HUD_GOLD if g.finished else PLAYER_LIGHT.get(g.player, HUD_GOLD)
        return dict(players=players, center=center, accent=accent)

    def _update_hud(self):
        g, now = self.game, time.monotonic()
        # 단계가 바뀔 때 큰 글자 연출
        if self.phase != self._last_phase:
            if self.phase == 'starting_robot':
                self.stage.toast('READY?', PLAYER_LIGHT.get(g.player, HUD_GOLD), f'{g.names[g.player]} · LEVEL {self.active_level}')
            elif self.phase == 'play':
                self._play_started = now
                self.stage.toast('GO!', '#4ADE80')
            elif self.phase == 'fault' and self._last_phase not in ('idle', 'finished'):
                self.stage.toast('STOP', '#F87171')
            if self.phase not in ('starting_robot','starting_belt','play','stopping_robot','returning'):
                self._play_started = None if self.phase != 'finished' else self._play_started
            self._last_phase = self.phase
        if len(g.history) > self._last_history:
            _turn, p, level, ok = g.history[-1]
            if g.finished and g.winner:
                self.stage.toast('WINNER!', HUD_GOLD, f'🏆 {g.names[g.winner]}')
            else:
                why = ' · 시간 초과' if (not ok and self._time_over) else ''
                self.stage.toast('SUCCESS!' if ok else 'FAIL', '#4ADE80' if ok else '#F87171', f'{g.names[p]} · LEVEL {level}{why}')
        self._last_history = len(g.history)
        # 무대 안내 문구
        cur = g.names[g.player]
        block = self.teleop_block_reason()
        msg, sub = {
            'idle': ('게임 시작 대기', block or '⏎ Enter 또는 ▶ 게임 시작'),
            'ready': ('✋ 손을 흔들어 시작!', f'{cur} · LEVEL {g.stage}'),
            'starting_robot': ('로봇 출발 준비…', '잠시만 기다려 주세요'),
            'starting_belt': ('컨베이어 출발!', ''),
            'play': ('', ''),
            'stopping_robot': ('판정 완료 · 로봇 정지', ''),
            'returning': ('HOME 복귀 중…', '다음 차례를 준비해 주세요'),
            'fault': ('일시 정지', '⚙ 설정에서 HOME(ZERO)을 다시 지정해 주세요'),
            'finished': (f'🏆 {g.names[g.winner]} 승리!' if g.winner else '게임 종료', '↺ 새 게임으로 다시 시작'),
        }.get(self.phase, ('', ''))
        if self.phase == 'ready' and now < self.wave_after:
            msg, sub = '플레이어 교대', f'다음 차례 : {cur}'
        if self.phase in ('stopping_robot', 'returning') and self._time_over:
            sub = '⏰ TIME OVER · ' + (sub or '판정: 실패')
        self.stage.message, self.stage.sub = msg, sub
        self.stage.color = HUD_GOLD if g.finished else PLAYER_LIGHT.get(g.player, HUD_GOLD)
        state = self._hud_state()
        self.hud.set_state(state)
        if self.spectator:
            self.spectator.hud.set_state(state)

    def _animate(self):
        views = [self.camera.view] + ([self.spectator.video] if self.spectator else [])
        if self.stage.animating or self.phase in ('starting_robot','starting_belt','play','stopping_robot','returning'):
            if self.phase == 'ready' and time.monotonic() < self.wave_after + 0.2:
                self._update_hud()              # 교대 시간이 끝나면 안내를 바꾼다
            for v in views:
                v.update()
        hud_state = self._hud_state()
        self.hud.set_state(hud_state)           # 게이지 깜빡임 / 타이머
        if self.spectator:
            self.spectator.hud.set_state(hud_state)

    def open_spectator(self):
        if self.spectator is None:
            self.spectator = SpectatorWindow(self.game)
            self.spectator.on_escape = lambda: self.stop_teleop('Esc 정지')
            self.changed.connect(self.spectator.refresh)
            self.camera.frame_ready.connect(self.spectator.video.set_image)
        self.refresh(); self.spectator.show(); self.spectator.raise_()

    def save_result(self):
        g = self.game
        try:
            new = not RESULT_CSV.exists() or RESULT_CSV.stat().st_size==0
            with RESULT_CSV.open('a',newline='',encoding='utf-8-sig') as f:
                w=csv.writer(f)
                if new: w.writerow(['시각']+[f'{p}_{k}' for p in g.players for k in ['이름','1단계','2단계','3단계','합계']]+['결과'])
                row=[datetime.now().strftime('%Y-%m-%d %H:%M:%S')]
                for p in g.players: row += [g.names[p]]+g.scores[p]+[g.total(p)]
                w.writerow(row+[g.result_text()])
        except OSError as exc: self.log('CSV 저장 실패: '+str(exc))

    def shutdown(self):
        self.flow_timer.stop()
        self.stop_teleop('프로그램 종료')
        self.conveyor.close()
        self.sound.stop()
        self.camera.stop()
        if self.spectator: self.spectator.close()
        if self._photo_dir:                         # 참가자 사진은 남기지 않는다
            shutil.rmtree(self._photo_dir, ignore_errors=True)
            self._photo_dir = None


class SpectatorWindow(QWidget):
    """관중 / 플레이어에게 보여 주는 큰 화면 (조작 버튼 없음)"""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.setWindowTitle("공 넣기 게임 - 관중 화면")
        self.resize(1500, 820)
        self.setObjectName("spectator")
        self.setStyleSheet(f"QWidget#spectator {{ background:{BG_GRADIENT}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(20)
        self.game = game
        self.on_escape = None                       # Esc 를 눌렀을 때 조종 정지 (GamePanel 이 지정)
        self.hud = HudBar(scale=1.35)
        lay.addWidget(self.hud)
        self.video = VideoView()                    # 손 모션 플레이어 (게임 패널의 카메라 영상을 그대로 받음)
        lay.addWidget(self.video, 1)
        self.banner = TurnBanner(scale=1.5)         # 다른 코드 호환용 (숨김)
        self.board = ScoreBoard(game, scale=1.25)
        for hidden in (self.banner, self.board):
            hidden.setParent(self); hidden.hide()

    def refresh(self):
        self.board.refresh()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
        elif event.key() == Qt.Key.Key_Escape:
            if self.on_escape:
                self.on_escape()
            self.showNormal()


# =========================================================
# 단독 실행 창
# =========================================================
class GameWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("공 넣기 게임 UI")
        self.resize(1360, 860)
        self.link = ServerLink(self)
        self.panel = GamePanel(send=self.link.send)
        self.link.line_received.connect(self.panel.handle_server_line)
        self.link.link_changed.connect(self.on_link)
        self.link.socket.stateChanged.connect(lambda _: self.update_conn())

        central = QWidget()
        self.game_page = central
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        self.btn_home = QPushButton("🏠")
        self.btn_home.setToolTip("처음 화면")
        self.btn_lobby = QPushButton("👥 입장")
        self.btn_lobby.setToolTip("플레이어 입장 (사진 / 이름)")
        self.btn_home.clicked.connect(self.show_title)
        self.btn_lobby.clicked.connect(self.show_lobby)
        for btn in (self.btn_home, self.btn_lobby):
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.panel.head_left.addWidget(btn)
        bar = QHBoxLayout()                                 # 서버 연결은 ⚙ 설정 서랍 안에
        bar.addWidget(QLabel("서버 IP"))
        self.ip = QLineEdit(DEFAULT_SERVER_IP)
        self.ip.setFixedWidth(160)
        bar.addWidget(self.ip)
        bar.addWidget(QLabel(f"포트 {SOCKET_PORT}"))
        self.btn_conn = QPushButton("연결")
        self.btn_disc = QPushButton("해제")
        self.btn_conn.clicked.connect(lambda: self.link.open(self.ip.text().strip()))
        self.btn_disc.clicked.connect(self.link.close)
        bar.addWidget(self.btn_conn)
        bar.addWidget(self.btn_disc)
        bar.addStretch(1)
        self.panel.settings_extra.addLayout(bar)
        lay.addWidget(self.panel, 1)

        # --- 화면 넘기기 : 시작 -> 입장 -> 게임 -> 결과 ---
        self.title = TitleScreen()
        self.lobby = LobbyScreen(self.panel.game.players, PLAYER_COLOR, sound=self.panel.sound)
        self.result = ResultScreen()
        self.stack = QStackedWidget()
        for page in (self.title, self.lobby, central, self.result):
            self.stack.addWidget(page)
        self.setCentralWidget(self.stack)
        self.setStyleSheet("QMainWindow { background:#f7f7f7; }")

        self.title.start_clicked.connect(self.show_lobby)
        self.title.skip_clicked.connect(self.show_game)
        self.lobby.back.connect(self.show_title)
        self.lobby.start_game.connect(self.start_from_lobby)
        self.lobby.camera_request.connect(lambda: self.panel.camera.start())
        self.panel.camera.frame_ready.connect(self.lobby.set_frame)
        self.panel.camera.camera_state.connect(
            lambda on: self.lobby.set_camera(on, self.panel.camera.status_text))
        self.result.again.connect(self.play_again)
        self.result.new_players.connect(self.show_lobby)
        self.result.home.connect(self.show_title)
        self.result.board.connect(self.show_game)
        self.panel.changed.connect(self._on_panel_changed)
        self._result_pending = False
        self.lobby.set_camera(self.panel.camera.running, self.panel.camera.status_text)

        # 시작 / 입장 화면에서는 손 흔들기로도 넘어간다
        self._waving = False
        self._wave_block_until = 0.0
        self._asking = False                    # 점수 삭제 확인 창이 떠 있는 중
        self.wave_timer = QTimer(self)
        self.wave_timer.setInterval(100)
        self.wave_timer.timeout.connect(self._poll_wave)
        self.wave_timer.start()

        self.update_conn()
        self.show_title() if SHOW_TITLE_SCREEN else self.show_game()

    # ---------- 화면 넘기기 ----------
    def _go(self, page):
        self.stack.setCurrentWidget(page)
        page.setFocus()
        self._wave_block_until = time.monotonic() + 1.5     # 화면이 바뀐 직후 같은 손 흔들기로 또 넘어가지 않게

    def _stop_if_running(self, reason):
        """조종 / 복귀 중일 때만 정지한다 (멈춰 있을 때 정지하면 HOME 을 다시 지정해야 하므로)"""
        if self.panel.phase not in ("idle", "fault", "finished"):
            self.panel.stop_teleop(reason)

    def show_title(self):
        self._stop_if_running("처음 화면으로 이동해 정지")
        self.lobby.cancel()
        self._go(self.title)
        self.panel.sound.lobby()
        self.update_conn()

    def show_lobby(self):
        if self._asking:                    # 확인 창이 떠 있는 동안 다시 흔든 손은 무시
            return
        self._stop_if_running("플레이어 입장 화면으로 이동해 정지")
        g = self.panel.game
        if g.history and not g.finished and not self._confirm_discard():
            self.show_game()                # 취소하면 점수를 둔 채 게임 화면으로
            return
        new_people = self.stack.currentWidget() is self.result      # 결과 화면의 '새 플레이어'
        self._fresh_game()
        self.lobby.reset({p: f"플레이어 {p}" for p in g.players} if new_people else g.names)
        self._go(self.lobby)
        self.panel.sound.lobby()
        if not self.panel.camera.worker:                    # 사진을 찍을 수 있게 카메라를 켠다
            self.panel.camera.start()

    def show_game(self):
        self._go(self.game_page)
        if self.panel.phase in ("idle", "fault", "ready"):
            self.panel.sound.stop()                         # 대기 화면 음악 끄기 (턴이 시작되면 게임 음악)

    def _confirm_discard(self):
        """진행 중인 경기의 점수를 지워도 되는지 묻는다 (기본값은 '아니오')"""
        yes, no = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
        self._asking = True
        try:
            return QMessageBox.question(self.panel, "플레이어 입장",
                                        "진행 중인 경기가 있습니다. 점수를 지우고 새로 입장할까요?",
                                        yes | no, no) == yes
        finally:
            self._asking = False

    def _fresh_game(self):
        """점수가 남아 있을 때만 초기화 (처음 상태면 그대로 둔다)"""
        g = self.panel.game
        if g.finished or g.history or g.turn:
            self.panel.new_game()

    def start_from_lobby(self, info):
        self._fresh_game()
        self.panel.set_players(info)
        self._begin_match()

    def play_again(self):
        self._fresh_game()
        self._begin_match()

    def _begin_match(self):
        self.show_game()
        reason = self.panel.teleop_block_reason()
        if reason or self.panel.phase != "idle":
            self.panel.log(f"게임 준비 완료 - {reason or 'HOME 지정 필요'} (준비되면 '게임 시작')")
        else:
            self.panel.start_game()                         # 바로 첫 참가자의 손 흔들기를 기다린다

    def _on_panel_changed(self):
        g = self.panel.game
        if g.finished and not self._result_pending and self.stack.currentWidget() is self.game_page:
            self._result_pending = True
            QTimer.singleShot(RESULT_DELAY_MS, self._show_result)
        elif not g.finished:
            self._result_pending = False
        self.update_conn()

    def _show_result(self):
        g = self.panel.game
        if not (self._result_pending and g.finished):
            return
        self.result.show_result(g, g.photos, PLAYER_COLOR)
        self._go(self.result)

    def _poll_wave(self):
        page = self.stack.currentWidget()
        gi = self.panel.camera.gesture
        waving = False
        if gi is not None and gi.running and page in (self.title, self.lobby):
            st = gi.get_state()
            waving = st.wave_start is not None and time.monotonic() - st.timestamp <= STALE_S
        rising, self._waving = waving and not self._waving, waving
        if not rising or time.monotonic() < self._wave_block_until:
            return
        if page is self.title:
            self.show_lobby()
        elif page is self.lobby:
            self.lobby.trigger()
            self._wave_block_until = time.monotonic() + 1.0

    def on_link(self, ok, text):
        self.panel.set_server_connected(ok, text)
        self.update_conn()

    def update_conn(self):
        self.btn_conn.setEnabled(self.link.idle)
        self.btn_disc.setEnabled(not self.link.idle)
        if not hasattr(self, "title"):
            return
        p = self.panel

        def dot(ok, text):
            return f"<span style='color:{'#4ADE80' if ok else '#F87171'}'>●</span> {text}"
        self.title.set_status("&nbsp;&nbsp;&nbsp;".join((
            dot(p.server_ok, "서버"), dot(p.robot_ok, "로봇"),
            dot(p.conveyor.ready and p.home_known, "컨베이어"), dot(p.camera.running, "카메라"))))

    def closeEvent(self, event):
        self.wave_timer.stop()
        self.panel.shutdown()               # 연결을 끊기 전에 조종 정지를 보낸다
        self.link.close()
        super().closeEvent(event)


def light_palette():
    p = QPalette()
    for role, color in {
        QPalette.ColorRole.Window: "#F7F7F7", QPalette.ColorRole.WindowText: "#222222",
        QPalette.ColorRole.Base: "#FFFFFF", QPalette.ColorRole.Text: "#222222",
        QPalette.ColorRole.Button: "#FFFFFF", QPalette.ColorRole.ButtonText: "#222222",
        QPalette.ColorRole.Highlight: "#2F6FED", QPalette.ColorRole.HighlightedText: "#FFFFFF",
    }.items():
        p.setColor(role, QColor(color))
    return p


def make_app(argv=None):
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyle("Fusion")
    app.setPalette(light_palette())
    app.setFont(QFont("Malgun Gothic", 10))
    return app


if __name__ == "__main__":
    app = make_app()
    win = GameWindow()
    win.show()
    sys.exit(app.exec())
