"""
협동로봇실습 - 공 넣기 게임 UI  (사람 vs 사람, 3단계)

  진행 순서 : A 1단계 -> B 1단계 -> A 2단계 -> B 2단계 -> A 3단계 -> B 3단계
  '게임 시작' -> 참가자가 손 흔들기 -> 조종 (제한 시간 없음)
  -> 관리자가 +1 점수를 준 뒤 '다음 플레이어' -> 다음 참가자가 손 흔들기 -> ...

  실행 방법 2가지
    1) 단독 실행        python game_ui.py
         - server.py 에 ROLE,UI 로 접속한다 (client.py 와 같은 규약).
         - server.py 는 UI 를 한 개만 받으므로, client.py 를 켜 둔 상태면 접속이 거절된다.
           (그래도 게임 진행 / 점수 기능은 서버 없이 그대로 동작한다)
    2) client.py 안에 탭으로 넣기 (권장 : 한 소켓으로 로봇 제어 + 게임 화면을 함께 쓴다)
         client.py 수정은 3줄 - 아래 INTEGRATION 참고

  카메라 화면 (손 모션 플레이어 모습) - 팀 저장소 YoogBot_Project 의 gesture_input.py 와 연동
    - 기본 소스 "gesture" : gesture_input.GestureInput(show_window=False) 를 이 UI 가 켜고,
      gi.get_frame() (손 뼈대 + 잠금/이동 상태 바가 그려진 영상) 과 gi.get_state() 를 화면에 보여 준다.
      GRIP / UNGRIP 이벤트는 on_event 콜백으로만 받고 get_event() 큐는 건드리지 않는다 (로봇 제어 코드 몫).
    - gesture_input.py 를 game_ui.py 와 같은 폴더에 둔다. (pip install mediapipe opencv-python numpy pillow)
    - 그 밖의 소스 : 0, 1 ... (웹캠 번호) / http://, rtsp:// (스트림) / 동영상 파일 / test (테스트 화면)
    - 한 카메라는 한 번만 열 수 있다. 로봇 제어 코드도 같은 프로그램 안에서 돈다면 GestureInput 을 하나만 만들어 같이 쓴다.
        방법 1) UI 가 켠 것을 로봇 코드가 사용 :  gi = panel.camera.gesture   (gesture 소스로 켠 뒤)
        방법 2) 로봇 코드가 켠 것을 UI 에 연결 :  panel.camera.attach_gesture(gi)
      로봇 제어 코드가 별도 프로그램이면 그쪽이 카메라를 쓰고, 여기서는 웹캠을 하나 더 달거나 스트림 주소를 쓴다.

  필요 패키지 : pip install PyQt6 opencv-python mediapipe numpy pillow
               (opencv / mediapipe 가 없으면 카메라만 꺼지고 나머지는 동작)

  손 제스처 로봇 조종 (teleop.py)
    - robot_server.py 에 접속한 뒤 '게임 시작' (관리자 모드 불필요). 참가자가 손을 흔들면 시작한다.
    - 조종 중에는 이 UI 가 gi.get_event() 큐를 읽어 로봇으로 보낸다.
    - 턴 변경 / 정지 버튼 / 카메라 끄기 / Esc / 창 닫기 때 조종을 멈춘다.
    - 라운드별 로봇 속도는 아래 STAGE_ROBOT_RATE.

INTEGRATION (client.py 에 붙이는 방법)
    # 1) 맨 위 import
    from game_ui import GamePanel
    # 2) MainWindow.__init__ 에서 self.tabs 를 만든 뒤 (예: '작업2 CSV' 탭 다음)
    self.game = GamePanel(send=lambda line: self.socket_ready_flag and
                          self.socket.write((line + "\\n").encode("utf-8")) > 0)
    self.tabs.addTab(self.game, "게임")
    # 3) MainWindow.on_message 의 맨 끝 (self.update_buttons() 바로 위) 과 socket_disconnected 에
    self.game.handle_server_line(line)              # on_message
    self.game.set_server_connected(False)           # socket_disconnected
    # 4) MainWindow.closeEvent 에 (카메라 스레드 정지)
    self.game.shutdown()
"""
import csv
import math
import sys
import time
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QObject, QRectF, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QKeySequence, QPainter, QPalette, QShortcut
from PyQt6.QtNetwork import QAbstractSocket, QTcpSocket
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from bgm import GameSound
from teleop import PERIOD_S as TELEOP_PERIOD_S, STALE_S, Teleop
from turn_flow import TurnFlow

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

PLAYER_COLOR = {"A": "#2F6FED", "B": "#E8590C"}
PLAYER_SOFT = {"A": "#E7EEFD", "B": "#FDEEE4"}


# =========================================================
# 게임 상태 (Qt 없이 테스트 가능한 순수 로직)
# =========================================================
class GameState:
    def __init__(self, players=PLAYERS, stages=STAGES, names=None):
        self.players = tuple(players)
        self.stages = stages
        self.names = dict(names or {p: f"플레이어 {p}" for p in self.players})
        self.reset()

    def reset(self):
        self.turn = 0                   # 0 .. total_turns-1
        self.finished = False
        self.scores = {p: [0] * self.stages for p in self.players}

    @property
    def total_turns(self):
        return len(self.players) * self.stages

    def turn_of(self, index):
        """턴 번호 -> (플레이어, 단계)"""
        return self.players[index % len(self.players)], index // len(self.players) + 1

    @property
    def player(self):
        return self.turn_of(self.turn)[0]

    @property
    def stage(self):
        return self.turn_of(self.turn)[1]

    def add_point(self, delta=1):
        """현재 턴의 플레이어 / 단계에 점수 추가 (0 미만으로는 내려가지 않는다)"""
        if self.finished:
            return False
        row = self.scores[self.player]
        if row[self.stage - 1] + delta < 0:
            return False
        row[self.stage - 1] += delta
        return True

    def next_turn(self):
        if self.finished:
            return False
        if self.turn + 1 >= self.total_turns:
            self.finished = True
        else:
            self.turn += 1
        return True

    def prev_turn(self):
        if self.finished:
            self.finished = False
            return True
        if self.turn == 0:
            return False
        self.turn -= 1
        return True

    def set_turn(self, index):
        if not 0 <= index < self.total_turns:
            return False
        self.turn = index
        self.finished = False
        return True

    def total(self, player):
        return sum(self.scores[player])

    def winners(self):
        best = max(self.total(p) for p in self.players)
        return [p for p in self.players if self.total(p) == best]

    def result_text(self):
        totals = " : ".join(str(self.total(p)) for p in self.players)
        win = self.winners()
        if len(win) > 1:
            return f"무승부 ({totals})"
        return f"{self.names[win[0]]} 승리 ({totals})"


# =========================================================
# 서버 연결 (단독 실행용) - client.py 의 소켓 처리와 같은 규약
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
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#1E2329"))
        if self.image is None or self.image.isNull():
            p.setPen(QColor("#9AA3AD"))
            f = p.font(); f.setPointSize(13); p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.placeholder)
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
        row = QHBoxLayout()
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
        lay.addLayout(row)
        self.lbl_gesture = QLabel()
        self.lbl_gesture.setStyleSheet("font-size:15px; font-weight:600; color:#222;")
        lay.addWidget(self.lbl_gesture)
        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet("color:#666; font-size:12px;")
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
            color, text = "#1F7A3E", "게임 종료 · " + game.result_text()
        else:
            color = PLAYER_COLOR.get(game.player, "#444")
            text = f"{game.stage}단계  ·  {game.names[game.player]} 차례"
            if status:
                text += f"<br><small>{status}</small>"
        if text == self.text() and color == getattr(self, "color", None):
            return
        self.color = color
        self.setText(text)
        self.setStyleSheet(
            f"background:{color}; color:white; border-radius:{int(12 * self.scale)}px;"
            f"font-size:{int(34 * self.scale)}px; font-weight:700; padding:{int(10 * self.scale)}px;"
        )


class ScoreBoard(QWidget):
    """플레이어 x 단계 점수표 (현재 턴 칸 강조)"""

    def __init__(self, game, scale=1.0, parent=None):
        super().__init__(parent)
        self.game = game
        self.scale = scale
        grid = QGridLayout(self)
        grid.setSpacing(int(6 * scale))
        grid.setContentsMargins(0, 0, 0, 0)
        heads = ["플레이어"] + [f"{s}단계" for s in range(1, game.stages + 1)] + ["합계"]
        for c, text in enumerate(heads):
            grid.addWidget(self._cell(text, head=True), 0, c)
        self.name_cells = {}
        self.cells = {}
        for r, p in enumerate(game.players, start=1):
            self.name_cells[p] = self._cell("")
            grid.addWidget(self.name_cells[p], r, 0)
            for c in range(1, game.stages + 2):
                self.cells[p, c] = self._cell("")
                grid.addWidget(self.cells[p, c], r, c)
        grid.setColumnStretch(0, 2)
        for c in range(1, game.stages + 2):
            grid.setColumnStretch(c, 1)

    def _cell(self, text, head=False):
        lab = QLabel(text)
        lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lab.setMinimumHeight(int((34 if head else 56) * self.scale))
        if head:
            lab.setStyleSheet(f"font-size:{int(14 * self.scale)}px; color:#666; font-weight:600;")
        return lab

    def refresh(self):
        g = self.game
        for p in g.players:
            soft = PLAYER_SOFT.get(p, "#f0f0f0")
            strong = PLAYER_COLOR.get(p, "#444")
            self.name_cells[p].setText(g.names[p])
            self.name_cells[p].setStyleSheet(
                f"background:{soft}; color:{strong}; border-radius:8px;"
                f"font-size:{int(20 * self.scale)}px; font-weight:700;")
            for s in range(1, g.stages + 1):
                cur = not g.finished and p == g.player and s == g.stage
                played = (s - 1) * len(g.players) + g.players.index(p) < g.turn or g.finished
                cell = self.cells[p, s]
                cell.setText(str(g.scores[p][s - 1]) if (played or cur) else "-")
                if cur:
                    style = f"background:white; border:{max(2, int(3 * self.scale))}px solid {strong}; color:{strong};"
                else:
                    style = "background:white; border:1px solid #dde1e6; color:#222;" if played else \
                            "background:#f3f4f6; border:1px solid #e5e7eb; color:#aaa;"
                cell.setStyleSheet(style + f"border-radius:8px; font-size:{int(24 * self.scale)}px; font-weight:600;")
            tot = self.cells[p, g.stages + 1]
            tot.setText(str(g.total(p)))
            lead = g.finished and p in g.winners()
            tot.setStyleSheet(
                f"background:{strong if lead else soft}; color:{'white' if lead else strong};"
                f"border-radius:8px; font-size:{int(28 * self.scale)}px; font-weight:800;")


class TurnStrip(QWidget):
    """A·1 B·1 A·2 ... 턴 순서 표시. 관리자 모드에서는 눌러서 해당 턴으로 이동"""
    turn_clicked = pyqtSignal(int)

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.buttons = []
        for i in range(game.total_turns):
            p, s = game.turn_of(i)
            b = QPushButton(f"{s}단계 {p}")
            b.setMinimumHeight(34)
            b.clicked.connect(lambda _=False, i=i: self.turn_clicked.emit(i))
            row.addWidget(b)
            self.buttons.append(b)

    def refresh(self, admin):
        g = self.game
        for i, b in enumerate(self.buttons):
            p, _ = g.turn_of(i)
            color = PLAYER_COLOR.get(p, "#444")
            if not g.finished and i == g.turn:
                style = f"background:{color}; color:white; border:1px solid {color}; font-weight:700;"
            elif i < g.turn or g.finished:
                style = f"background:{PLAYER_SOFT.get(p)}; color:{color}; border:1px solid {PLAYER_SOFT.get(p)};"
            else:
                style = "background:white; color:#888; border:1px dashed #c5c9d1;"
            b.setStyleSheet("QPushButton{" + style + "border-radius:6px; font-size:13px; padding:4px 6px;}")
            b.setEnabled(admin)
            b.setCursor(Qt.CursorShape.PointingHandCursor if admin else Qt.CursorShape.ArrowCursor)


# =========================================================
# 게임 패널 (단독 창 / client.py 탭 공용)
# =========================================================
class GamePanel(QWidget):
    changed = pyqtSignal()

    def __init__(self, send=None, game=None, parent=None):
        """send : 서버로 한 줄을 보내는 함수 (성공하면 True). None 이면 로봇 버튼 없이 점수판만."""
        super().__init__(parent)
        self.send = send
        self.game = game or GameState()
        self.admin = False
        self.server_ok = False
        self.robot_ok = False
        self.robot_busy = False
        self.robot_text = "-"
        self.spectator = None
        self.teleop = Teleop(lambda line: bool(self.send and self.send(line)))
        self.teleop_timer = QTimer(self)
        self.teleop_timer.setInterval(int(TELEOP_PERIOD_S * 1000))
        self.teleop_timer.timeout.connect(self._teleop_tick)
        self.flow = TurnFlow()
        self.flow_timer = QTimer(self)
        self.flow_timer.setInterval(100)
        self.flow_timer.timeout.connect(self._flow_tick)
        self.sound = GameSound(self)
        self._sound_key = None

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel("공 넣기 게임")
        title.setStyleSheet("font-size:20px; font-weight:700; color:#222;")
        head.addWidget(title)
        head.addStretch(1)
        self.lbl_server = QLabel()
        self.lbl_robot = QLabel()
        for lab in (self.lbl_server, self.lbl_robot):
            lab.setStyleSheet("font-size:13px;")
            head.addWidget(lab)
        self.btn_spectator = QPushButton("관중 화면")
        self.btn_spectator.clicked.connect(self.open_spectator)
        self.btn_admin = QPushButton("관리자 모드")
        self.btn_admin.setCheckable(True)
        self.btn_admin.clicked.connect(self.toggle_admin)
        self.btn_sound = QPushButton("🔊 음악")
        self.btn_sound.setCheckable(True)           # 눌림 = 음소거
        self.btn_sound.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_sound.setEnabled(self.sound.available)
        self.btn_sound.toggled.connect(self.toggle_sound)
        head.addWidget(self.btn_sound)
        head.addWidget(self.btn_spectator)
        head.addWidget(self.btn_admin)
        root.addLayout(head)

        self.banner = TurnBanner()
        root.addWidget(self.banner)
        self.strip = TurnStrip(self.game)
        self.strip.turn_clicked.connect(self.jump_turn)
        root.addWidget(self.strip)
        self.board = ScoreBoard(self.game)

        # 가운데 : 왼쪽 카메라 (손 모션 플레이어) | 오른쪽 점수판 + 관리자 + 로그
        body = QHBoxLayout()
        body.setSpacing(12)
        root.addLayout(body, 1)
        self.camera = CameraPanel()
        self.camera.camera_state.connect(lambda _: self.update_overlay())
        self.camera.gesture_event.connect(
            lambda ev: self.log(f"손 제스처 {ev} ({'집기' if ev == 'GRIP' else '놓기'}) - {self.game.names[self.game.player]}"))
        body.addWidget(self.camera, 3)
        side = QVBoxLayout()
        side.setSpacing(12)
        body.addLayout(side, 2)

        # --- 게임 시작 (참가자용, 관리자 모드가 아니어도 보인다) ---
        self.btn_teleop = QPushButton("▶ 게임 시작")
        self.btn_teleop.setObjectName("start")
        self.btn_teleop.setFocusPolicy(Qt.FocusPolicy.NoFocus)      # 키보드 입력으로 로봇이 시작되지 않게
        self.btn_teleop.clicked.connect(self.toggle_teleop)
        side.addWidget(self.btn_teleop)
        self.btn_stop = QPushButton("■ 정지  (Esc)")          # 조종 중에만 보인다
        self.btn_stop.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_stop.setStyleSheet("color:#C0392B; border:2px solid #C0392B; font-weight:700; padding:8px;")
        self.btn_stop.clicked.connect(lambda _=False: self.stop_teleop("조종 정지"))
        self.btn_stop.hide()
        side.addWidget(self.btn_stop)
        self.lbl_teleop = QLabel()
        self.lbl_teleop.setWordWrap(True)
        self.lbl_teleop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_teleop.setStyleSheet("color:#555; font-size:13px;")
        side.addWidget(self.lbl_teleop)
        side.addWidget(self.board)

        # --- 관리자 영역 ---
        self.admin_box = QGroupBox("관리자")
        grid = QGridLayout(self.admin_box)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.btn_plus = QPushButton("+1  성공")
        self.btn_minus = QPushButton("-1  정정")
        self.btn_prev = QPushButton("◀  이전 턴")
        self.btn_next = QPushButton("다음 턴  ▶")
        self.btn_robot = QPushButton("로봇 동작")
        self.btn_reset = QPushButton("새 게임")
        self.btn_plus.setObjectName("plus")
        self.btn_next.setObjectName("next")
        self.btn_plus.clicked.connect(lambda: self.add_point(1))
        self.btn_minus.clicked.connect(lambda: self.add_point(-1))
        self.btn_prev.clicked.connect(self.prev_turn)
        self.btn_next.clicked.connect(self.next_turn)
        self.btn_robot.clicked.connect(self.run_robot)
        self.btn_reset.clicked.connect(self.reset_game)
        grid.addWidget(self.btn_plus, 0, 0, 1, 2)
        grid.addWidget(self.btn_minus, 0, 2)
        grid.addWidget(self.btn_prev, 1, 0)
        grid.addWidget(self.btn_next, 1, 1, 1, 2)
        grid.addWidget(self.btn_robot, 2, 0, 1, 2)
        grid.addWidget(self.btn_reset, 2, 2)
        self.name_edits = {}
        names = QHBoxLayout()
        for p in self.game.players:
            names.addWidget(QLabel(f"{p} 이름"))
            e = QLineEdit(self.game.names[p])
            e.setMaxLength(12)
            e.editingFinished.connect(lambda p=p, e=e: self.rename(p, e.text()))
            names.addWidget(e)
            self.name_edits[p] = e
        grid.addLayout(names, 3, 0, 1, 3)
        hint = QLabel("단축키 :  +  성공  ·  -  정정  ·  →  다음 턴  ·  ←  이전 턴  ·  Esc  조종 정지")
        hint.setStyleSheet("color:#888; font-size:12px;")
        grid.addWidget(hint, 4, 0, 1, 3)
        side.addWidget(self.admin_box)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(80)
        side.addWidget(self.log_view, 1)            # 남는 높이는 로그가 차지 (위쪽 간격이 벌어지지 않게)

        ctx = Qt.ShortcutContext.WidgetWithChildrenShortcut
        self.camera.camera_state.connect(self._on_camera_state)
        for keys, fn in ((("+", "="), lambda: self.add_point(1)), (("-",), lambda: self.add_point(-1)),
                         (("Right",), self.next_turn), (("Left",), self.prev_turn)):
            for k in keys:
                sc = QShortcut(QKeySequence(k), self)
                sc.setContext(ctx)
                sc.activated.connect(lambda fn=fn: self.admin and fn())
        # 정지 키는 창 어디에 포커스가 있어도, 관리자 여부와 상관없이 동작한다
        esc = QShortcut(QKeySequence("Esc"), self)
        esc.setContext(Qt.ShortcutContext.WindowShortcut)
        esc.activated.connect(lambda: self.stop_teleop("조종 정지 (Esc)"))

        self.setStyleSheet("""
            QPushButton { background:#ffffff; border:1px solid #c5c9d1; border-radius:6px;
                          padding:9px 12px; font-size:14px; }
            QPushButton:hover { background:#f2f5fa; }
            QPushButton:checked { background:#222; color:white; border-color:#222; }
            QPushButton:disabled { background:#eceef2; color:#a8adb5; border-color:#e1e4e8; }
            QPushButton#plus { background:#1F9D55; color:white; border-color:#1F9D55;
                               font-size:18px; font-weight:700; padding:14px; }
            QPushButton#plus:disabled { background:#bfe3cd; border-color:#bfe3cd; }
            QPushButton#next { font-size:16px; font-weight:700; }
            QPushButton#start { background:#2F6FED; color:white; border-color:#2F6FED;
                                font-size:20px; font-weight:700; padding:16px; }
            QPushButton#start[running="true"] { background:#C0392B; border-color:#C0392B; }
            QPushButton#start:disabled { background:#eceef2; color:#a8adb5; border-color:#e1e4e8; }
            QGroupBox { font-size:14px; font-weight:600; border:1px solid #d0d0d0; border-radius:8px;
                        margin-top:10px; padding-top:12px; background:#fafafa; }
            QGroupBox::title { subcontrol-origin: margin; left:10px; padding:0 4px; }
            QComboBox { background:white; border:1px solid #bfc4cb; border-radius:4px; padding:5px; font-size:13px; }
            QCheckBox { font-size:13px; }
        """)
        if self.sound.error:
            self.log(self.sound.error)
        self.log("게임 준비 완료")
        self.refresh()
        self.flow_timer.start()
        if CAMERA_AUTOSTART:
            self.camera.start()

    # ---------- 외부(서버) 연동 ----------
    def set_server_connected(self, ok, text=""):
        self.server_ok = ok
        if not ok:
            self.stop_teleop("서버 연결이 끊겨 조종 정지")
            self.robot_ok = False
            self.robot_busy = False
        if text:
            self.log(text)
        self.refresh()

    def handle_server_line(self, line):
        """server.py 가 UI 로 보내는 줄을 그대로 넘겨 받는다 (client.py on_message 와 같은 입력)"""
        parts = line.strip().split(",")
        event = parts[0]
        if event == "HELLO" and parts[1:2] == ["OK"]:
            self.server_ok = True
        elif event == "ROBOT":
            self.robot_ok = parts[1:2] == ["CONNECTED"]
            if not self.robot_ok:
                self.stop_teleop("로봇 연결이 끊겨 조종 정지")
                self.robot_busy = False
            self.log("로봇 " + ("연결됨" if self.robot_ok else "연결 끊김"))
        elif event == "TELEOP" and len(parts) >= 2:
            self.teleop.on_robot_line(line)
            self.robot_text = {"MOVING": "시작 위치로 이동", "PICKING": "집는 중", "READY": "조종 중",
                               "OFF": "대기", "BLOCKED": "조종 거부"}.get(parts[1], parts[1])
            self.log("로봇 조종 · " + self.robot_text + "".join(f" ({reason})" for reason in parts[2:]))
            if not self.teleop.active:
                self.teleop_timer.stop()
                if self.flow.phase == "play":       # 로봇이 거부했거나 스스로 멈춤
                    self.flow.stop()
        elif event == "LIMIT" and len(parts) >= 2:
            self.log(f"더 갈 수 없음 (최소 높이 / 팔 길이): {DIRECTION_KO.get(parts[1], parts[1])}")
        elif event in ("GRIPPER_ON", "GRIPPER_OFF"):
            self.log("그리퍼 " + ("닫힘" if event == "GRIPPER_ON" else "열림"))
        elif event == "STATE" and len(parts) >= 2:
            self.robot_busy = parts[1] == "BUSY"
            self.robot_text = {"BUSY": "동작 중", "IDLE": "대기", "ERROR": "오류"}.get(parts[1], parts[1])
            if parts[1] == "ERROR":
                self.log("로봇 동작 오류")
        elif event in ("DONE", "Q5DONE"):
            self.log("로봇 동작 완료")
        elif event == "ERROR":
            self.log("서버 오류: " + ",".join(parts[1:]))
        else:
            return
        self.refresh()

    def robot_command(self):
        return ROBOT_COMMAND_PER_STAGE.get(self.game.stage, ROBOT_COMMAND)

    # ---------- 손 제스처 로봇 조종 ----------
    def teleop_block_reason(self):
        """게임을 시작할 수 없는 이유 (시작할 수 있으면 빈 문자열)"""
        if self.game.finished:
            return "게임이 끝났습니다 (새 게임은 관리자 모드)"
        if not (self.send and self.server_ok):
            return "서버에 연결해 주세요"
        if not self.robot_ok:
            return "로봇이 연결되지 않았습니다 (DART Studio 실행 확인)"
        return ""

    def can_teleop(self):
        gi = self.camera.gesture
        return bool(not self.teleop_block_reason()
                    and self.camera.running and gi is not None and gi.running)

    def toggle_teleop(self):
        """큰 버튼 : 게임 시작 / 준비 취소 / 다음 플레이어"""
        if self.flow.phase == "play":
            self.next_turn()
        elif self.flow.phase == "ready":
            self.stop_teleop("조종 정지")
        elif not self.teleop_block_reason():
            self._wait_ready()

    def _wait_ready(self, delay=0.0):
        """손 인식 카메라를 켜고 참가자의 손 흔들기를 기다린다"""
        if not isinstance(self.camera.worker, GestureWorker):       # 꺼져 있거나 다른 영상 소스
            source = self.camera.source.currentText().strip()
            self.camera.start(source if parse_gesture_source(source) is not None else "gesture")
        self.flow.wait_ready(time.monotonic(), delay)
        g = self.game
        self.log(f"{g.stage}단계 {g.names[g.player]} 준비 - 손을 흔들면 시작합니다")
        self.refresh()

    def _begin_teleop(self):
        g = self.game
        if self.teleop.start(self.camera.gesture, STAGE_ROBOT_RATE[g.stage - 1]):
            self.flow.start_play()
            self.teleop_timer.start()
            self.log(f"게임 시작 - {g.stage}단계 {g.names[g.player]} · 로봇이 시작 위치로 이동합니다")
        else:
            self.flow.stop()
        self.refresh()

    def _flow_tick(self):
        now = time.monotonic()
        if self.flow.phase == "ready":
            gi = self.camera.gesture
            if gi is not None and gi.running and not self.teleop_block_reason():
                st = gi.get_state()
                if now - st.timestamp <= STALE_S and self.flow.update_ready(st.wave_start):
                    self._begin_teleop()
        else:
            return
        self.update_teleop_button()
        self.update_status()

    def _on_camera_state(self, _running):
        if self.flow.phase == "ready" and self.camera.worker is None:       # 열기 실패 / 카메라를 끔
            self.stop_teleop("카메라를 켜지 못해 게임을 시작하지 않았습니다")
        self.update_teleop_button()

    def _stop_robot(self):
        if self.teleop.active:
            self.teleop.stop()
            self.teleop_timer.stop()
            if self.camera.gesture is not None:
                self.camera.gesture.lock()

    def stop_teleop(self, reason=""):
        if not (self.teleop.active or self.flow.phase in ("ready", "play")):
            return
        self._stop_robot()
        self.flow.stop()
        if reason:
            self.log(reason)
        self.refresh()

    def _teleop_tick(self):
        gi = self.camera.gesture
        if gi is None or not gi.running:
            self.stop_teleop("카메라가 꺼져 조종 정지")
            return
        self.teleop.tick(gi)

    def update_teleop_button(self):
        g, flow = self.game, self.flow
        reason = self.teleop_block_reason()
        enabled, running = True, flow.phase == "ready"
        self.btn_stop.setVisible(flow.phase == "play")
        if flow.phase == "ready":
            label, hint = "■ 취소  (Esc)", "참가자가 손을 펴고 좌우로 흔들어 주세요"
        elif flow.phase == "play":
            label = "결과 보기 ▶" if g.turn + 1 >= g.total_turns else "다음 플레이어 ▶"
            hint = ("손을 1초 가만히 둔 뒤 움직이세요. 점수(+1)를 준 뒤 넘기세요" if self.teleop.ready
                    else "로봇이 움직이는 중입니다. 기다려 주세요")
        else:
            label = "▶ 게임 시작" if g.finished else f"▶ 게임 시작  ·  {g.names[g.player]}"
            enabled = not reason
            hint = reason or "누른 뒤 참가자가 손을 흔들면 시작합니다"
        self.btn_teleop.setText(label)
        self.btn_teleop.setEnabled(enabled)
        self.lbl_teleop.setText(hint)
        if self.btn_teleop.property("running") != running:
            self.btn_teleop.setProperty("running", running)
            self.btn_teleop.style().unpolish(self.btn_teleop)
            self.btn_teleop.style().polish(self.btn_teleop)

    def status_line(self):
        """배너 둘째 줄과 카메라 화면에 보여 줄 (긴 문구, 짧은 문구)"""
        flow = self.flow
        if self.game.finished:
            return "", ""
        if flow.phase == "ready":
            wait = flow.handover_left(time.monotonic())
            if wait > 0:
                return f"교대해 주세요 · {math.ceil(wait)}초 뒤 손 흔들기", "교대"
            return "손을 흔들어 주세요", "손 흔들기"
        if flow.phase == "play":
            return "조종 중", "조종 중"
        return "", ""

    def update_status(self):
        long_text, _ = self.status_line()
        for banner in [self.banner] + ([self.spectator.banner] if self.spectator else []):
            banner.render_state(self.game, long_text)
        self.update_overlay()
        self._sync_sound()

    # ---------- 배경음악 ----------
    def _sync_sound(self):
        """조종 중에는 단계별 배경음악, 게임이 끝나면 팡파르, 그 밖에는 조용히"""
        if self.flow.phase == "play":
            key = ("play", self.game.turn)
        elif self.game.finished:
            key = ("finish",)
        else:
            key = None
        if key == self._sound_key:
            return
        self._sound_key = key
        if key is None:
            self.sound.stop()
        elif key[0] == "play":
            self.sound.play(self.game.stage)
        else:
            self.sound.finish()

    def toggle_sound(self, muted):
        self.sound.set_muted(muted)
        self.btn_sound.setText("🔇 음악" if muted else "🔊 음악")

    # ---------- 관리자 동작 ----------
    def toggle_admin(self):
        if self.btn_admin.isChecked() and ADMIN_PIN:
            pin, ok = QInputDialog.getText(self, "관리자 모드", "비밀번호",
                                           QLineEdit.EchoMode.Password)
            if not ok or pin != ADMIN_PIN:
                self.btn_admin.setChecked(False)
                return
        self.set_admin(self.btn_admin.isChecked())

    def set_admin(self, on):
        self.admin = on
        self.btn_admin.setChecked(on)
        self.log("관리자 모드 " + ("켜짐" if on else "꺼짐"))
        self.refresh()

    def add_point(self, delta):
        if self.game.add_point(delta):
            p, s = self.game.player, self.game.stage
            self.log(f"{s}단계 {self.game.names[p]} {'+' if delta > 0 else ''}{delta}점 "
                     f"(단계 {self.game.scores[p][s - 1]}점 / 합계 {self.game.total(p)}점)")
            self.refresh()

    def _new_turn(self):
        self.flow.reset()

    def next_turn(self):
        in_match = self.flow.phase != "idle"
        if not self.game.next_turn():
            return
        self.stop_teleop("턴이 바뀌어 조종 정지")
        self._new_turn()
        if self.game.finished:
            self.log("게임 종료 - " + self.game.result_text())
            self.save_result()
        else:
            self.log(f"턴 변경 -> {self.game.stage}단계 {self.game.names[self.game.player]}")
            if in_match and not self.teleop_block_reason():     # 진행 중이었으면 다음 참가자의 손 흔들기를 기다린다
                self._wait_ready(HANDOVER_S)
        self.refresh()

    def prev_turn(self):
        if self.game.prev_turn():
            self.stop_teleop("턴이 바뀌어 조종 정지")
            self._new_turn()
            self.log(f"턴 되돌림 -> {self.game.stage}단계 {self.game.names[self.game.player]}")
            self.refresh()

    def jump_turn(self, index):
        if self.admin and self.game.set_turn(index):
            self.stop_teleop("턴이 바뀌어 조종 정지")
            self._new_turn()
            self.log(f"턴 지정 -> {self.game.stage}단계 {self.game.names[self.game.player]}")
            self.refresh()

    def rename(self, player, name):
        name = name.strip() or f"플레이어 {player}"
        if self.game.names[player] != name:
            self.game.names[player] = name
            self.refresh()

    def reset_game(self, confirm=True):
        if confirm and QMessageBox.question(self, "새 게임", "점수를 모두 지우고 새 게임을 시작할까요?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.stop_teleop("새 게임이라 조종 정지")
        self.game.reset()
        self._new_turn()
        self.log("새 게임 시작")
        self.refresh()

    def run_robot(self):
        cmd = self.robot_command()
        if cmd and self.send and self.send(cmd):
            self.robot_busy = True
            self.robot_text = "요청 보냄"
            self.log(f"로봇 명령 전송: {cmd}")
            self.refresh()

    def save_result(self):
        g = self.game
        new = not RESULT_CSV.exists() or RESULT_CSV.stat().st_size == 0
        try:
            with RESULT_CSV.open("a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["시각"] + [f"{p}_{k}" for p in g.players
                                           for k in ["이름"] + [f"{s}단계" for s in range(1, g.stages + 1)] + ["합계"]]
                               + ["결과"])
                row = [datetime.now().strftime("%Y-%m-%d %H:%M:%S")]
                for p in g.players:
                    row += [g.names[p]] + g.scores[p] + [g.total(p)]
                w.writerow(row + [g.result_text()])
            self.log(f"결과 저장: {RESULT_CSV.name}")
        except OSError as exc:
            self.log(f"결과 저장 실패: {exc}")

    # ---------- 화면 ----------
    def open_spectator(self):
        if self.spectator is None:
            self.spectator = SpectatorWindow(self.game)
            self.spectator.on_escape = lambda: self.stop_teleop("조종 정지 (Esc)")
            self.changed.connect(self.spectator.refresh)
            self.camera.frame_ready.connect(self.spectator.video.set_image)
            self.camera.camera_state.connect(lambda on: on or self.spectator.video.clear("카메라 꺼짐"))
        self.spectator.refresh()
        self.update_status()
        self.spectator.show()
        self.spectator.raise_()

    def update_overlay(self):
        """카메라 화면 왼쪽 위에 '지금 조작하는 플레이어' 표시"""
        g = self.game
        text = "" if g.finished else f"{g.stage}단계 · {g.names[g.player]}"
        short = self.status_line()[1]
        if short:
            text += f" · {short}"
        y = 0.15 if isinstance(self.camera.worker, GestureWorker) else 0.0   # gesture_input 상태 바(66/480) 피하기
        views = [self.camera.view] + ([self.spectator.video] if self.spectator else [])
        for v in views:
            v.overlay, v.overlay_y = text, y
            v.update()

    def shutdown(self):
        """창을 닫을 때 호출 (조종 / 카메라 스레드 정지)"""
        self.flow_timer.stop()
        self.stop_teleop()
        self.sound.stop()
        self.camera.stop()
        if self.spectator:
            self.spectator.close()

    def log(self, text):
        self.log_view.appendPlainText(f"[{datetime.now():%H:%M:%S}] {text}")

    def refresh(self):
        g = self.game
        self.strip.refresh(self.admin)
        self.board.refresh()
        self.admin_box.setVisible(self.admin)
        playing = not g.finished
        self.btn_plus.setEnabled(playing)
        self.btn_minus.setEnabled(playing and g.scores[g.player][g.stage - 1] > 0)
        self.btn_next.setEnabled(playing)
        self.btn_next.setText("게임 종료  ■" if playing and g.turn + 1 >= g.total_turns else "다음 턴  ▶")
        self.btn_prev.setEnabled(g.finished or g.turn > 0)
        cmd = self.robot_command()
        self.btn_robot.setEnabled(bool(cmd and self.send and self.server_ok and self.robot_ok
                                       and not self.robot_busy and playing))
        self.btn_robot.setToolTip(cmd or "ROBOT_COMMAND 미설정 (로봇 담당과 명령을 정한 뒤 설정)")
        self.btn_robot.setText(f"로봇 동작 ({cmd})" if cmd else "로봇 동작 (미설정)")

        def dot(ok, text):
            return f"<span style='color:{'#1F9D55' if ok else '#C0392B'}'>●</span> {text}"
        self.lbl_server.setText(dot(self.server_ok, "서버 " + ("연결" if self.server_ok else "미연결")))
        robot = ("연결 · " + self.robot_text) if self.robot_ok else "미연결"
        self.lbl_robot.setText(dot(self.robot_ok, "로봇 " + robot) + "   ")
        self.update_teleop_button()
        self.update_status()
        self.changed.emit()


class SpectatorWindow(QWidget):
    """관중 / 플레이어에게 보여 주는 큰 화면 (조작 버튼 없음)"""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.setWindowTitle("공 넣기 게임 - 관중 화면")
        self.resize(1500, 820)
        self.setStyleSheet("background:#f4f5f7;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 24)
        lay.setSpacing(20)
        self.game = game
        self.on_escape = None                       # Esc 를 눌렀을 때 조종 정지 (GamePanel 이 지정)
        self.banner = TurnBanner(scale=1.5)
        lay.addWidget(self.banner)
        body = QHBoxLayout()
        body.setSpacing(20)
        lay.addLayout(body, 1)
        self.video = VideoView()                    # 손 모션 플레이어 (게임 패널의 카메라 영상을 그대로 받음)
        body.addWidget(self.video, 3)
        right = QVBoxLayout()
        self.board = ScoreBoard(game, scale=1.25)
        right.addWidget(self.board)
        right.addStretch(1)
        body.addLayout(right, 2)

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
        lay = QVBoxLayout(central)
        lay.setContentsMargins(8, 8, 8, 8)
        bar = QHBoxLayout()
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
        lay.addLayout(bar)
        lay.addWidget(self.panel, 1)
        self.setCentralWidget(central)
        self.setStyleSheet("QMainWindow, QWidget#central { background:#f7f7f7; }"
                           "QLineEdit { background:white; border:1px solid #bfc4cb; border-radius:4px;"
                           " padding:5px; font-size:13px; }")
        self.update_conn()

    def on_link(self, ok, text):
        self.panel.set_server_connected(ok, text)
        self.update_conn()

    def update_conn(self):
        self.btn_conn.setEnabled(self.link.idle)
        self.btn_disc.setEnabled(not self.link.idle)

    def closeEvent(self, event):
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
