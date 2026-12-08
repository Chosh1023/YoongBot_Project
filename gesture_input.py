"""
협동로봇실습 최종 프로젝트 - 손 제스처 입력 모듈 (gesture_input.py)

  노트북 카메라 + MediaPipe Hand Landmarker 로 손 1개를 인식해서
  로봇팔 제어에 쓸 제스처 상태값을 만든다.
  로봇 제어 코드는 이 모듈이 주는 이벤트 / 상태값만 읽어서 쓰면 된다.

  단독 실행 (인식 테스트) :  ..\\kw2026\\Scripts\\python.exe gesture_input.py [--camera 0]
                            창에서 q 또는 ESC : 종료
  필요 패키지            :  pip install mediapipe opencv-python numpy pillow   (mediapipe 0.10.x 이상, Tasks API 사용)
                            (pillow 는 화면 한글 표시용, 없으면 영문으로 표시)
  화면                   :  상단 상태 바 [손 인식 / 판정 진행] [주먹·GRIP] [보자기·UNGRIP] [잠금 / 준비 / 이동]
                            현재 상태 칸에 색이 들어오고, 이벤트가 발생하면 1초간 흰 테두리 표시
  모델 파일              :  models/hand_landmarker.task  (없으면 처음 실행할 때 자동으로 다운로드)

  ── 조작 순서 ──────────────────────────────────────────────────
    1. 잠금     손이 처음 보이면 항상 잠겨 있다. 로봇은 정지.
    2. 해제     주먹 또는 보자기로 ARM_HOLD_S(1초) 동안 손을 가만히 두면 풀리고, 그 위치가 기준점이 된다.
    3. 이동     기준점에서 벗어난 방향으로 이동 (주먹, 보자기 둘 다 가능)
                  좌/우   state.move = "LEFT" / "RIGHT" / "STOP"
                  위/아래 state.lift = "UP"   / "DOWN"  / "STOP"
                  앞/뒤   state.depth = "FORWARD" / "BACKWARD" / "STOP"
                          숫자 1 (검지만) = 앞,  숫자 2 (검지·중지) = 뒤.  손 위치와 상관없이 모양만 본다.
    4. 그리퍼   손 모양을 바꾸면 바로 이벤트가 발생한다. 이동 잠금은 그대로 유지된다. (다시 기다릴 필요 없음)
                  보자기 → 주먹 : "GRIP"   (공깃돌 집기)   잠금이 풀려 있을 때만
                  주먹 → 보자기 : "UNGRIP" (그리퍼 열기)   잠겨 있어도 발생 (놓는 타이밍을 놓치지 않게)

    * 처음 보이는 손이 주먹이어도 GRIP 은 나오지 않는다.
    * 놓기는 RELEASE_FRAMES(2프레임), 나머지는 STABLE_FRAMES(4프레임) 만에 확정한다.
    * 다시 잠기는 경우 : 손을 한 프레임이라도 놓침, 애매한 손 모양이 UNKNOWN_LOCK_S(1초) 이상 지속,
      카메라 영상을 읽지 못함, 로봇 코드가 lock() 호출.
      잠깐 애매하거나 모양이 바뀌는 중에는 잠그지 않고 그동안만 정지한다.
    * 좌/우는 카메라를 보고 있는 사람 기준이다. (화면은 거울 모드)
      로봇 좌표계의 어느 방향(+y / -y 등)으로 보낼지는 로봇 제어 쪽에서 정한다.
    * MOVE_REFERENCE = "center" 로 바꾸면 화면 중앙이 기준점이 되고, 중앙에서만 잠금이 풀린다.
    * 좌/우는 화면 폭의 DEADZONE(8%), 위/아래는 화면 높이의 DEADZONE_Y(10%) 이상 벗어나면 이동.
    * move 와 lift 는 동시에 켜지지 않는다. 대각선이면 더 많이 벗어난 축 하나만 이동한다.
    * 속도에는 state.speed (0~1) 를 쓴다. 데드존 경계에서 0 이고, SPEED_RAMP_S 보다 빠르게 올라가지 않는다.
      offset / offset_y 는 제한이 없는 원래 이동량이며 STOP 인 축에도 값이 들어 있다.

  ── 게임 준비 신호 ──────────────────────────────────────────────
    손을 편 채 좌우로 흔들면 (WAVE_WINDOW_S 안에 WAVE_STROKES 번 오가면) state.wave_start 에
    흔들기를 시작한 시각이 들어간다. 흔들지 않으면 None.

  ── 로봇 제어 쪽에서 쓰는 법 ──────────────────────────────────────
    from gesture_input import GestureInput

    gi = GestureInput(camera_index=0, show_window=True)
    gi.start()
    try:
        while gi.running:
            ev = gi.get_event(timeout=0.05)   # "GRIP" / "UNGRIP" / None
            if ev == "GRIP":
                ...                           # 공깃돌 집기 → 투하 높이로 이동
            elif ev == "UNGRIP":
                ...                           # 그리퍼 열기

            st = gi.get_state()               # 매 프레임 갱신되는 현재 상태 (GestureState)
            if st.move == "LEFT":
                ...                           # 왼쪽으로 조금 이동 (속도는 st.speed 활용)
            elif st.move == "RIGHT":
                ...
            elif st.lift == "UP":
                ...                           # 위로 조금 이동
            elif st.lift == "DOWN":
                ...                           # 아래로 조금 이동 (로봇 쪽에서 높이 하한을 반드시 제한)
            else:
                ...                           # 정지 (잠금 상태도 여기)
    finally:
        gi.stop()

    - 로봇 동작이 끝날 때까지 블로킹되는 구조라면, 동작 중에 쌓인 이벤트를 gi.clear_events() 로 비우면 된다.
    - PyQt 화면에 영상을 넣고 싶으면 show_window=False 로 두고 gi.get_frame() (BGR 이미지) 을 쓰면 된다.
"""
import argparse
import math
import os
import queue
import threading
import time
import urllib.request
from dataclasses import dataclass

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

try:
    from PIL import Image, ImageDraw, ImageFont        # 화면 한글 표시용 (없으면 영문으로 표시)
except ImportError:
    Image = ImageDraw = ImageFont = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "models", "hand_landmarker.task")
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/latest/hand_landmarker.task")

# ── 카메라 ─────────────────────────────────────────────
CAMERA_INDEX = 0
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
MIRROR = True                  # 거울 모드 (사용자 기준 오른쪽 = 화면 오른쪽)

# ── 제스처 판정 (손가락별 비율 = 손끝-손목 거리 / 둘째마디(PIP)-손목 거리) ──
FOLDED_RATIO = 0.95            # 이보다 작으면 그 손가락은 '접힘'
EXTENDED_RATIO = 1.15          # 이보다 크면 그 손가락은 '펴짐'
SIGN_FOLDED_RATIO = 1.0        # 숫자 1 / 2 에서 나머지 손가락을 '접힘'으로 보는 기준 (인식이 안 되면 올린다)
# 시작 신호 : 손 흔들기 (가운뎃손가락 끝의 좌우 움직임)
WAVE_AMPLITUDE = 0.06          # 한 번 오가는 최소 거리 (화면 폭 대비). 잘 안 되면 내린다
WAVE_STROKES = 3               # 방향을 바꿔 가며 이만큼 움직이면 흔들기 (오 - 왼 - 오)
WAVE_WINDOW_S = 2.0            # 이 시간(초) 안에
DEPTH_FRAMES = 4               # 1 / 2 가 연속 이만큼 보여야 앞뒤 이동 (손을 펴는 중의 순간 모양 방지)
DEPTH_SPEED = 0.5              # 앞뒤 이동의 속도 비율 (0~1)
STABLE_FRAMES = 4              # 같은 제스처가 연속 몇 프레임 나와야 확정할지 (오인식 방지)
RELEASE_FRAMES = 2             # 주먹 → 보자기(놓기)는 반응이 빨라야 하므로 더 적게
LOST_TIMEOUT_S = 0.5           # 손이 이 시간(초) 이상 안 보이면 gesture = NONE

# ── 이동 잠금 해제 (주먹 / 보자기로 손을 가만히 두면 이동 가능) ──
ARM_HOLD_S = 1.0               # 이 시간(초) 동안 가만히 두면 잠금 해제
ARM_STILL_X = 0.04             # '가만히' 로 보는 좌우 흔들림 한계 (화면 폭 대비)
ARM_STILL_Y = 0.05             # '가만히' 로 보는 상하 흔들림 한계 (화면 높이 대비)
UNKNOWN_LOCK_S = 1.0           # 애매한 손 모양이 이 시간(초) 이상 이어지면 다시 잠금
SPEED_RAMP_S = 0.8             # speed 가 0 에서 1 까지 올라가는 데 걸리는 최소 시간(초)
MAX_RAMP_DT = 0.1              # 프레임이 밀려도 한 번에 올리는 시간은 이 값까지

# ── 좌/우 이동 판정 (값은 화면 폭 대비 비율) ─────────────────
MOVE_REFERENCE = "anchor"      # "anchor": 잠금이 풀린 위치 기준 / "center": 화면 중앙 기준 (중앙에서만 잠금 해제)
DEADZONE = 0.08                # 기준점에서 이만큼 벗어나면 LEFT / RIGHT
DEADZONE_RELEASE = 0.05        # 이 안으로 돌아오면 STOP (경계에서 떨리지 않게 하는 히스테리시스)
MAX_OFFSET = 0.30              # offset 이 ±1.0 이 되는 이동 거리
SMOOTHING = 0.5                # 손 좌표 지수평활 계수 (0~1, 클수록 반응 빠르고 덜 부드러움)

# ── 위/아래 이동 판정 (값은 화면 높이 대비 비율) ──────────────
DEADZONE_Y = 0.10              # 기준점에서 이만큼 벗어나면 UP / DOWN
DEADZONE_Y_RELEASE = 0.065     # 이 안으로 돌아오면 STOP
MAX_OFFSET_Y = 0.35            # offset_y 가 ±1.0 이 되는 이동 거리
AXIS_STICKINESS = 1.2          # 대각선에서 이동 중인 축에 주는 가중치 (좌우 ↔ 상하 가 떨리지 않게)

# ── MediaPipe 손 랜드마크 번호 ───────────────────────────
WRIST = 0
FINGER_TIP_PIP = [(8, 6), (12, 10), (16, 14), (20, 18)]   # 검지, 중지, 약지, 새끼 (엄지는 판정에서 제외)
PALM_IDS = [0, 5, 9, 13, 17]                               # 손바닥 중심 계산용
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),
    (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12),
    (9, 13), (13, 14), (14, 15), (15, 16),
    (13, 17), (17, 18), (18, 19), (19, 20), (0, 17),
]

GESTURE_COLORS = {"FIST": (60, 60, 235), "OPEN": (80, 210, 80), "NONE": (160, 160, 160)}


@dataclass(frozen=True)
class GestureState:
    """로봇 제어 쪽에 넘겨주는 현재 상태 (읽기 전용 스냅샷)"""
    hand: bool = False             # 이번 프레임에 손이 보이는지
    gesture: str = "NONE"          # 확정된 제스처 : "NONE" / "OPEN" / "FIST"
    move: str = "STOP"             # 좌우 명령   : "STOP" / "LEFT" / "RIGHT"  (잠금이 풀렸을 때만 LEFT/RIGHT)
    offset: float = 0.0            # 기준점 대비 좌우 이동량 -1.0 ~ +1.0 (오른쪽 +), 이동할 수 없는 상태면 0
    hand_x: float | None = None    # 손바닥 중심의 화면 x 좌표 0.0(왼쪽) ~ 1.0(오른쪽), 손이 없으면 None
    event: str | None = None       # 이번 프레임에 발생한 이벤트 : "GRIP" / "UNGRIP" / None
    fps: float = 0.0
    timestamp: float = 0.0         # time.monotonic() 기준
    lift: str = "STOP"             # 상하 명령   : "STOP" / "UP" / "DOWN"  (잠금이 풀렸을 때만 UP/DOWN)
    offset_y: float = 0.0          # 기준점 대비 상하 이동량 -1.0 ~ +1.0 (위 +), 이동할 수 없는 상태면 0
    hand_y: float | None = None    # 손바닥 중심의 화면 y 좌표 0.0(위) ~ 1.0(아래), 손이 없으면 None
    armed: bool = False            # 이동 잠금이 풀렸는지
    arm_progress: float = 0.0      # 잠금 해제 진행도 0.0 ~ 1.0
    speed: float = 0.0             # 이동 속도 비율 0.0 ~ 1.0 (데드존 경계에서 0, 급히 올라가지 않음)
    wave_start: float | None = None  # 손을 흔드는 중이면 흔들기를 시작한 시각 (게임 시작 신호)
    depth: str = "STOP"            # 앞뒤 명령 : "STOP" / "FORWARD"(숫자 1) / "BACKWARD"(숫자 2)


def ensure_model(path=MODEL_PATH):
    """모델 파일이 없으면 MediaPipe 공식 저장소에서 내려받는다."""
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    print(f"[gesture] 손 인식 모델 다운로드 중 ... ({MODEL_URL})")
    tmp = path + ".part"
    urllib.request.urlretrieve(MODEL_URL, tmp)
    os.replace(tmp, path)
    return path


def depth_sign(ratios):
    """숫자 1 이면 FORWARD, 숫자 2 이면 BACKWARD, 그 밖에는 STOP"""
    if len(ratios) != 4:
        return "STOP"
    if ratios[0] > EXTENDED_RATIO and max(ratios[1:]) < SIGN_FOLDED_RATIO:
        return "FORWARD"
    if min(ratios[:2]) > EXTENDED_RATIO and max(ratios[2:]) < SIGN_FOLDED_RATIO:
        return "BACKWARD"
    return "STOP"


def classify_hand(world_landmarks):
    """손 랜드마크(3D, 미터 단위)로 FIST / OPEN / UNKNOWN 판정. (판정 결과, 손가락별 비율) 반환"""
    wrist = world_landmarks[WRIST]

    def dist(a, b):
        return math.dist((a.x, a.y, a.z), (b.x, b.y, b.z))

    ratios = []
    folded = extended = 0
    for tip, pip in FINGER_TIP_PIP:
        ratio = dist(world_landmarks[tip], wrist) / max(dist(world_landmarks[pip], wrist), 1e-6)
        ratios.append(ratio)
        if ratio < FOLDED_RATIO:
            folded += 1
        elif ratio > EXTENDED_RATIO:
            extended += 1

    if folded >= 3 and extended == 0:
        return "FIST", ratios
    if depth_sign(ratios) != "STOP":                 # 숫자 1 / 2 는 주먹도 보자기도 아니다
        return "UNKNOWN", ratios
    if extended >= 3 and folded == 0:
        return "OPEN", ratios
    return "UNKNOWN", ratios


def decide_move(dx, prev_move):
    """기준점과의 거리 dx 로 LEFT / RIGHT / STOP 결정 (히스테리시스 적용)"""
    if dx > DEADZONE or (prev_move == "RIGHT" and dx > DEADZONE_RELEASE):
        return "RIGHT"
    if dx < -DEADZONE or (prev_move == "LEFT" and dx < -DEADZONE_RELEASE):
        return "LEFT"
    return "STOP"


def decide_lift(dy, prev_lift):
    """기준점과의 높이 차 dy (위가 +) 로 UP / DOWN / STOP 결정 (히스테리시스 적용)"""
    if dy > DEADZONE_Y or (prev_lift == "UP" and dy > DEADZONE_Y_RELEASE):
        return "UP"
    if dy < -DEADZONE_Y or (prev_lift == "DOWN" and dy < -DEADZONE_Y_RELEASE):
        return "DOWN"
    return "STOP"


def decide_direction(dx, dy, prev_move, prev_lift):
    """(move, lift) 결정. 두 축이 모두 벗어나면 데드존 대비 더 많이 벗어난 축 하나만 남긴다."""
    move = decide_move(dx, prev_move)
    lift = decide_lift(dy, prev_lift)
    if move != "STOP" and lift != "STOP":
        score_x = abs(dx) / DEADZONE * (AXIS_STICKINESS if prev_move != "STOP" else 1.0)
        score_y = abs(dy) / DEADZONE_Y * (AXIS_STICKINESS if prev_lift != "STOP" else 1.0)
        if score_x >= score_y:
            lift = "STOP"
        else:
            move = "STOP"
    return move, lift


def target_speed(dx, dy, move, lift):
    """이동 중인 축에서 데드존 경계를 0, 최대 이동 거리를 1 로 본 속도 비율"""
    if move != "STOP":
        distance, start, full = abs(dx), DEADZONE, MAX_OFFSET
    elif lift != "STOP":
        distance, start, full = abs(dy), DEADZONE_Y, MAX_OFFSET_Y
    else:
        return 0.0
    return float(np.clip((distance - start) / (full - start), 0.0, 1.0))


class GestureTracker:
    """BGR 프레임을 한 장씩 넣으면 GestureState 를 돌려주는 핵심 로직 (카메라 / 스레드 없음)"""

    def __init__(self, model_path=MODEL_PATH, landmarker=None):
        """landmarker 를 넘기면 그것을 사용 (테스트용 가짜 인식기), 없으면 모델 파일로 생성"""
        if landmarker is None:
            ensure_model(model_path)
            with open(model_path, "rb") as f:      # 경로에 한글이 있어도 되도록 바이트로 읽어서 전달
                model_bytes = f.read()
            options = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=model_bytes),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=0.6,
                min_hand_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            landmarker = vision.HandLandmarker.create_from_options(options)
        self.landmarker = landmarker

        self._last_ts_ms = -1
        self._last_time = None
        self._fps = 0.0

        self._stable = "NONE"           # 확정된 제스처
        self._candidate = None
        self._candidate_count = 0
        self._last_seen = 0.0
        self._unknown_since = None
        self._hand_x = None
        self._hand_y = None
        self.lock()                     # 잠금 / 이동 상태 초기화
        self._wave_x = None             # 흔들기 : 마지막 끝 위치, 방향, 방향을 바꾼 시각들
        self._wave_dir = 0
        self._wave_seen = 0.0
        self._wave_strokes = []

        # 화면 표시용 정보
        self.landmarks = None
        self.raw_gesture = "NONE"
        self.ratios = []
        self.last_event = None
        self.last_event_time = 0.0

    def close(self):
        self.landmarker.close()

    def lock(self):
        """이동을 잠근다. 다시 움직이려면 손을 ARM_HOLD_S 동안 가만히 둬야 한다."""
        self._armed = False
        self._arm_origin = None
        self._arm_since = 0.0
        self._arm_progress = 0.0
        self._move = self._lift = self._depth = "STOP"
        self._speed = 0.0
        self._depth_sign = "STOP"       # 확인 중인 1 / 2
        self._depth_count = 0
        self._reanchor = False
        self.anchor_x = self.anchor_y = None

    @property
    def candidate(self):
        """확정 대기 중인 제스처 (없으면 None)"""
        return self._candidate

    @property
    def candidate_count(self):
        return self._candidate_count

    @property
    def candidate_need(self):
        """확정 대기 중인 제스처가 확정되려면 필요한 프레임 수"""
        if self._stable == "FIST" and self._candidate == "OPEN":
            return RELEASE_FRAMES
        return STABLE_FRAMES

    def process(self, frame_bgr, now=None):
        now = time.monotonic() if now is None else now
        ts_ms = max(int(now * 1000), self._last_ts_ms + 1)   # VIDEO 모드는 타임스탬프가 계속 증가해야 함
        self._last_ts_ms = ts_ms

        dt = 0.0
        if self._last_time is not None and now > self._last_time:
            dt = now - self._last_time
            inst = 1.0 / dt
            self._fps = inst if self._fps == 0 else 0.9 * self._fps + 0.1 * inst
        self._last_time = now

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        result = self.landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts_ms)

        event = None
        shape_ok = False                # 지금 보이는 손 모양이 확정된 주먹 / 보자기와 같은지
        hand = bool(result.hand_landmarks)
        if hand:
            lm = result.hand_landmarks[0]
            world = result.hand_world_landmarks[0] if result.hand_world_landmarks else lm
            self.landmarks = lm
            self.raw_gesture, self.ratios = classify_hand(world)
            self._last_seen = now

            hx = sum(lm[i].x for i in PALM_IDS) / len(PALM_IDS)
            hy = sum(lm[i].y for i in PALM_IDS) / len(PALM_IDS)
            self._hand_x = hx if self._hand_x is None else SMOOTHING * hx + (1 - SMOOTHING) * self._hand_x
            self._hand_y = hy if self._hand_y is None else SMOOTHING * hy + (1 - SMOOTHING) * self._hand_y
            event = self._update_gesture(self.raw_gesture)
            shape_ok = self.raw_gesture == self._stable
            sign = depth_sign(self.ratios)
            self._check_unknown(now, sign)
            self._depth_count = self._depth_count + 1 if sign == self._depth_sign and sign != "STOP" else 1
            self._depth_sign = sign
            if not self._armed:
                self._update_arming(shape_ok, now)
        else:
            self.landmarks = None
            self.raw_gesture = "NONE"
            self.ratios = []
            self._candidate = None
            self._candidate_count = 0
            self._unknown_since = None
            self._hand_x = self._hand_y = None
            self.lock()                              # 손을 한 프레임이라도 놓치면 바로 잠금
            if self._stable != "NONE" and now - self._last_seen > LOST_TIMEOUT_S:
                self._stable = "NONE"

        move = lift = depth = "STOP"
        offset = offset_y = speed = 0.0
        ramp = min(dt, MAX_RAMP_DT) / SPEED_RAMP_S
        if self._armed and self._depth_sign != "STOP" and self._depth_count >= DEPTH_FRAMES:
            depth = self._depth_sign
            speed = min(DEPTH_SPEED, (self._speed if depth == self._depth else 0.0) + ramp)
            self._reanchor = True
        elif self._armed and shape_ok:
            if self._reanchor:                       # 앞뒤 이동 뒤에는 지금 손 위치를 새 기준점으로 (튀지 않게)
                self._reanchor = False
                if MOVE_REFERENCE == "anchor":
                    self.anchor_x, self.anchor_y = self._hand_x, self._hand_y
            ref_x, ref_y = self.reference_point()
            dx = self._hand_x - ref_x
            dy = ref_y - self._hand_y                # 화면 y 는 아래로 갈수록 커지므로 뒤집어서 위가 +
            move, lift = decide_direction(dx, dy, self._move, self._lift)
            offset = float(np.clip(dx / MAX_OFFSET, -1.0, 1.0))
            offset_y = float(np.clip(dy / MAX_OFFSET_Y, -1.0, 1.0))
            if (move, lift) != (self._move, self._lift):
                self._speed = 0.0                    # 방향이 바뀌면 속도는 0 부터 다시
            # 올라갈 때만 속도 변화를 제한하고, 줄거나 멈출 때는 바로 따른다
            speed = min(target_speed(dx, dy, move, lift), self._speed + ramp)
        self._move, self._lift, self._depth, self._speed = move, lift, depth, speed

        open_hand = hand and sum(r >= FOLDED_RATIO for r in self.ratios) >= 3
        wave_start = self._update_wave(self.landmarks[12].x if open_hand else None, now)

        if event:
            self.last_event = event
            self.last_event_time = now

        return GestureState(
            hand=hand,
            gesture=self._stable,
            move=move,
            offset=offset,
            hand_x=self._hand_x if hand else None,
            event=event,
            fps=self._fps,
            timestamp=now,
            lift=lift,
            offset_y=offset_y,
            hand_y=self._hand_y if hand else None,
            armed=self._armed,
            arm_progress=self._arm_progress,
            speed=speed,
            wave_start=wave_start,
            depth=depth,
        )

    def _update_wave(self, x, now):
        """편 손의 좌우 위치 x (없으면 None) 로 흔들기를 판정. 흔드는 중이면 시작 시각, 아니면 None"""
        if x is None:
            if now - self._wave_seen > LOST_TIMEOUT_S:     # 잠깐 놓친 것은 이어서 센다
                self._wave_x, self._wave_dir, self._wave_strokes = None, 0, []
        else:
            self._wave_seen = now
            if self._wave_x is None:
                self._wave_x = x
            move = x - self._wave_x
            if move * self._wave_dir > 0:                  # 같은 방향으로 더 가는 중
                self._wave_x = x
            elif abs(move) >= WAVE_AMPLITUDE:
                self._wave_x, self._wave_dir = x, 1 if move > 0 else -1
                self._wave_strokes.append(now)
        self._wave_strokes = [t for t in self._wave_strokes if now - t <= WAVE_WINDOW_S]
        return self._wave_strokes[-WAVE_STROKES] if len(self._wave_strokes) >= WAVE_STROKES else None

    def reference_point(self):
        """이동량을 재는 기준점 (x, y). MOVE_REFERENCE 설정에 따라 잠금이 풀린 위치 또는 화면 중앙"""
        if MOVE_REFERENCE == "anchor" and self.anchor_x is not None:
            return self.anchor_x, self.anchor_y
        return 0.5, 0.5

    def _check_unknown(self, now, sign="STOP"):
        """애매한 손 모양이 오래 이어지면 잠근다. (잠깐이면 그동안만 정지) 숫자 1 / 2 는 제외"""
        if self.raw_gesture != "UNKNOWN" or sign != "STOP":
            self._unknown_since = None
        elif self._unknown_since is None:
            self._unknown_since = now
        elif now - self._unknown_since >= UNKNOWN_LOCK_S:
            self.lock()

    def _update_arming(self, shape_ok, now):
        """주먹 / 보자기 모양으로 손을 ARM_HOLD_S 동안 가만히 두면 잠금을 풀고 그 위치를 기준점으로 잡는다."""
        x, y = self._hand_x, self._hand_y
        in_place = MOVE_REFERENCE != "center" or (abs(x - 0.5) <= DEADZONE and abs(y - 0.5) <= DEADZONE_Y)
        if not (shape_ok and in_place):
            self._arm_origin = None
            self._arm_progress = 0.0
            return
        if (self._arm_origin is None or abs(x - self._arm_origin[0]) > ARM_STILL_X
                or abs(y - self._arm_origin[1]) > ARM_STILL_Y):
            self._arm_origin = (x, y)                # 처음이거나 움직였으면 시간을 다시 잰다
            self._arm_since = now
        self._arm_progress = min((now - self._arm_since) / ARM_HOLD_S, 1.0)
        if self._arm_progress >= 1.0 - 1e-6:
            self._armed = True
            self._arm_progress = 1.0
            self.anchor_x, self.anchor_y = x, y

    def _update_gesture(self, raw):
        """원시 판정값을 candidate_need 프레임 만큼 확인한 뒤 확정하고, 바뀌는 순간 이벤트를 돌려준다.
        이동 잠금은 바꾸지 않는다. GRIP 은 잠금이 풀려 있을 때만, UNGRIP 은 항상 발생한다."""
        if raw == "UNKNOWN":                 # 애매한 손 모양은 무시 (이전 확정값 유지)
            return None
        if raw == self._stable:
            self._candidate = None
            self._candidate_count = 0
            return None

        if raw == self._candidate:
            self._candidate_count += 1
        else:
            self._candidate = raw
            self._candidate_count = 1
        if self._candidate_count < self.candidate_need:
            return None

        prev = self._stable
        self._stable = raw
        self._candidate = None
        self._candidate_count = 0
        if prev == "FIST" and raw == "OPEN":
            return "UNGRIP"
        if prev == "OPEN" and raw == "FIST" and self._armed:
            return "GRIP"
        return None


def _shade(frame, x1, y1, x2, y2, color, alpha):
    h, w = frame.shape[:2]
    x1, x2 = max(0, x1), min(w, x2)
    y1, y2 = max(0, y1), min(h, y2)
    if x2 <= x1 or y2 <= y1:
        return
    roi = frame[y1:y2, x1:x2]
    roi[:] = (roi * (1 - alpha) + np.array(color, dtype=np.float32) * alpha).astype(np.uint8)


# ── 화면 글자 : 한글은 Pillow + 맑은 고딕, 폰트가 없으면 OpenCV 영문 ──
KOREAN_FONT_PATHS = [
    r"C:\Windows\Fonts\malgunbd.ttf",
    r"C:\Windows\Fonts\malgun.ttf",
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",
    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf",
]


def _find_korean_font():
    if ImageFont is None:
        return None
    for path in KOREAN_FONT_PATHS:
        if os.path.isfile(path):
            try:
                ImageFont.truetype(path, 12)
                return path
            except OSError:
                pass
    return None


KOREAN_FONT = _find_korean_font()
_font_cache = {}


def _t(ko, en):
    """한글 폰트가 있으면 한글, 없으면 영문 문구"""
    return ko if KOREAN_FONT else en


def _add_text(items, text, xy, size, color=(255, 255, 255), align="left", stroke=0):
    """글자는 모아 두었다가 _render_texts 에서 한 번에 그린다. (xy 의 y 는 글자 세로 중앙, color 는 BGR)"""
    items.append((text, xy, size, color, align, stroke))


def _render_texts(frame, items):
    if not items:
        return
    if KOREAN_FONT:
        img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(img)
        for text, xy, size, color, align, stroke in items:
            if size not in _font_cache:
                _font_cache[size] = ImageFont.truetype(KOREAN_FONT, size)
            draw.text(xy, text, font=_font_cache[size], fill=tuple(reversed(color)),
                      anchor="mm" if align == "center" else "lm",
                      stroke_width=stroke, stroke_fill=(0, 0, 0))
        frame[:] = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)
        return
    for text, (x, y), size, color, align, stroke in items:
        scale, thick = size / 30, max(1, round(size / 14))
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thick)
        org = (x - tw // 2 if align == "center" else x, y + th // 2)
        if stroke:
            cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), thick + 2 * stroke, cv2.LINE_AA)
        cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, thick, cv2.LINE_AA)


BAR_H = 66                                   # 상단 상태 바 높이 (px)
MOVE_COLOR = (0, 165, 255)
READY_COLOR = (170, 120, 30)                 # 잠금이 풀렸고 정지 중
GESTURE_KO = {"FIST": "주먹", "OPEN": "보자기", "UNKNOWN": "애매함", "NONE": "없음"}


def _draw_chip(frame, items, x1, x2, title, sub, active, color, flash):
    y1, y2 = 6, BAR_H - 6
    if active:
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, -1)
    else:
        cv2.rectangle(frame, (x1, y1), (x2, y2), (95, 95, 95), 1)
    if flash:
        cv2.rectangle(frame, (x1 - 3, y1 - 3), (x2 + 3, y2 + 3), (255, 255, 255), 3)
    text_color = (255, 255, 255) if active else (140, 140, 140)
    cx = (x1 + x2) // 2
    _add_text(items, title, (cx, 26), 21, text_color, "center")
    _add_text(items, sub, (cx, 49), 13, text_color, "center")


def draw_status_bar(frame, tracker, state, items):
    """화면 상단 상태 바 : [손 인식 / 판정 진행] [주먹·GRIP] [보자기·UNGRIP] [상하좌우 이동]"""
    w = frame.shape[1]
    _shade(frame, 0, 0, w, BAR_H, (20, 20, 20), 0.8)
    cell = w // 4
    flash = tracker.last_event if (tracker.last_event and state.timestamp - tracker.last_event_time < 1.0) else None

    # ① 손 인식 여부 + 제스처 확정 진행도
    if state.hand:
        dot, title = (80, 210, 80), _t("손 인식", "HAND")
    elif state.gesture != "NONE":
        dot, title = (0, 200, 255), _t("손 놓침", "LOST")          # LOST_TIMEOUT_S 안쪽
    else:
        dot, title = (120, 120, 120), _t("손 없음", "NO HAND")
    cv2.circle(frame, (18, 24), 7, dot, -1, cv2.LINE_AA)
    _add_text(items, title, (32, 24), 19, (240, 240, 240))

    cand = tracker.candidate
    if cand:
        n, need = tracker.candidate_count, tracker.candidate_need
        sub = _t(f"{GESTURE_KO[cand]} 판정 중 {n}/{need}", f"{cand} {n}/{need}")
        cv2.rectangle(frame, (10, BAR_H - 9), (cell - 10, BAR_H - 5), (70, 70, 70), -1)
        cv2.rectangle(frame, (10, BAR_H - 9), (10 + (cell - 20) * n // need, BAR_H - 5),
                      GESTURE_COLORS[cand], -1)
    elif state.hand:
        sign = depth_sign(tracker.ratios)
        shape = ("손 흔들기" if state.wave_start else {"FORWARD": "숫자 1", "BACKWARD": "숫자 2"}.get(sign)
                 or GESTURE_KO.get(tracker.raw_gesture, '-'))
        sub = _t(f"현재 모양: {shape}", f"raw: {'WAVE' if state.wave_start else tracker.raw_gesture}")
    else:
        sub = _t("손을 보여주세요", "show your hand")
    _add_text(items, sub, (12, 46), 13, (190, 190, 190))

    # ② 주먹 → GRIP   ③ 보자기 → UNGRIP
    _draw_chip(frame, items, cell + 4, 2 * cell - 4, _t("주먹", "FIST"), _t("GRIP · 집기", "GRIP"),
               state.gesture == "FIST", GESTURE_COLORS["FIST"], flash == "GRIP")
    _draw_chip(frame, items, 2 * cell + 4, 3 * cell - 4, _t("보자기", "OPEN"), _t("UNGRIP · 놓기", "UNGRIP"),
               state.gesture == "OPEN", GESTURE_COLORS["OPEN"], flash == "UNGRIP")

    # ④ 상하좌우 이동 : 잠금 → 준비(진행 막대) → 이동 가능 / 이동 중
    x1, x2 = 3 * cell + 4, w - 4
    if state.armed:
        direction = state.move if state.move != "STOP" else state.lift
        direction = direction if direction != "STOP" else state.depth
        title = {"FORWARD": _t("앞으로 (1)", "FWD"), "BACKWARD": _t("뒤로 (2)", "BACK"),
                 "LEFT": _t("◀ 왼쪽", "< LEFT"), "RIGHT": _t("오른쪽 ▶", "RIGHT >"),
                 "UP": _t("▲ 위", "^ UP"), "DOWN": _t("▼ 아래", "v DOWN")}.get(direction, _t("이동 가능", "READY"))
        sub = _t(f"속도 {state.speed:.2f}", f"speed {state.speed:.2f}")
    elif state.arm_progress > 0:
        title = _t(f"준비 {int(state.arm_progress * 100)}%", f"HOLD {int(state.arm_progress * 100)}%")
        sub = _t("그대로 유지", "keep still")
    else:
        title = _t("잠금", "LOCKED")
        sub = _t("손을 가만히", "hold still") if state.hand else _t("손을 보여주세요", "show your hand")
    _draw_chip(frame, items, x1, x2, title, sub, state.armed,
               MOVE_COLOR if _is_moving(state) else READY_COLOR, False)
    if not state.armed and state.arm_progress > 0:
        cv2.rectangle(frame, (x1 + 6, BAR_H - 5), (x2 - 6, BAR_H - 2), (70, 70, 70), -1)
        cv2.rectangle(frame, (x1 + 6, BAR_H - 5), (x1 + 6 + int((x2 - x1 - 12) * state.arm_progress), BAR_H - 2),
                      MOVE_COLOR, -1)


def _is_moving(state):
    return state.move != "STOP" or state.lift != "STOP" or state.depth != "STOP"


def draw_overlay(frame, tracker, state):
    """인식 결과를 프레임 위에 그린다 (제자리 수정)."""
    h, w = frame.shape[:2]
    color = GESTURE_COLORS.get(state.gesture, (160, 160, 160))
    items = []

    # 이동 가이드 : 기준선(세로 = 좌우, 가로 = 상하) + 데드존 + 기준점에서 현재 손 위치로의 화살표
    # ("center" 설정은 중앙에서만 잠금이 풀리므로 잠겨 있어도 가이드를 보여준다)
    if state.armed or (MOVE_REFERENCE == "center" and state.hand):
        ref_x, ref_y = tracker.reference_point()
        ax, ay = int(ref_x * w), int(ref_y * h)
        dz, dz_y = int(DEADZONE * w), int(DEADZONE_Y * h)
        _shade(frame, ax - dz, BAR_H, ax + dz, h, (0, 200, 200), 0.18)
        _shade(frame, 0, max(BAR_H, ay - dz_y), w, ay + dz_y, (0, 200, 200), 0.18)
        cv2.line(frame, (ax, BAR_H), (ax, h), (0, 220, 220), 2)
        if ay > BAR_H:
            cv2.line(frame, (0, ay), (w, ay), (0, 220, 220), 2)
        if state.hand_x is not None and state.hand_y is not None:
            hand_pt = (int(state.hand_x * w), int(state.hand_y * h))
            arrow_color = MOVE_COLOR if _is_moving(state) else (200, 200, 200)
            cv2.arrowedLine(frame, (ax, ay), hand_pt, arrow_color, 4, tipLength=0.25)

    # 손 랜드마크
    if tracker.landmarks:
        pts = [(int(p.x * w), int(p.y * h)) for p in tracker.landmarks]
        for a, b in HAND_CONNECTIONS:
            cv2.line(frame, pts[a], pts[b], (240, 240, 240), 2, cv2.LINE_AA)
        for p in pts:
            cv2.circle(frame, p, 4, color, -1, cv2.LINE_AA)

    # 상단 상태 바
    draw_status_bar(frame, tracker, state, items)

    # 하단 디버그 정보 (임계값 조정용)
    _shade(frame, 0, h - 48, 330, h, (0, 0, 0), 0.55)
    hand_x = f"{state.hand_x:.2f}" if state.hand_x is not None else "-"
    hand_y = f"{state.hand_y:.2f}" if state.hand_y is not None else "-"
    ratio_text = " ".join(f"{r:.2f}" for r in tracker.ratios) if tracker.ratios else "-"
    _add_text(items, f"fps {state.fps:4.1f}   hand x {hand_x}  y {hand_y}", (8, h - 34), 13, (220, 220, 220))
    _add_text(items, f"r [{ratio_text}]  F<{FOLDED_RATIO} O>{EXTENDED_RATIO}", (8, h - 14), 12, (170, 170, 170))
    _add_text(items, _t("q / ESC : 종료", "q / ESC : quit"), (w - 110, h - 14), 13, (200, 200, 200))

    # 이벤트 표시 (1초 동안 화면 가운데)
    if tracker.last_event and state.timestamp - tracker.last_event_time < 1.0:
        ev_color = GESTURE_COLORS["FIST"] if tracker.last_event == "GRIP" else GESTURE_COLORS["OPEN"]
        _add_text(items, tracker.last_event + "!", (w // 2, h // 2), 64, ev_color, "center", stroke=4)

    _render_texts(frame, items)
    return frame


def open_camera(index=CAMERA_INDEX, width=FRAME_WIDTH, height=FRAME_HEIGHT):
    cap = None
    if os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):     # 윈도우는 DirectShow 가 더 빨리 열림
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            cap = None
    if cap is None:
        cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"카메라 {index} 번을 열 수 없습니다. (다른 프로그램이 사용 중인지 확인)")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    return cap


class GestureInput:
    """카메라 읽기 + 제스처 인식을 백그라운드 스레드에서 돌리고, 결과를 이벤트 큐 / 상태값으로 제공한다."""

    def __init__(self, camera_index=CAMERA_INDEX, show_window=False, on_event=None,
                 window_name="Gesture Input", model_path=MODEL_PATH):
        """
        camera_index : 노트북 내장 카메라는 보통 0
        show_window  : True 면 OpenCV 창으로 인식 화면을 띄움
        on_event     : 이벤트 발생 시 호출할 함수 f(event: str, state: GestureState)
                       (카메라 스레드에서 호출되므로 오래 걸리는 로봇 동작은 넣지 말고 get_event() 를 쓸 것)
        """
        self.camera_index = camera_index
        self.show_window = show_window
        self.on_event = on_event
        self.window_name = window_name
        self.model_path = model_path

        self.error = None
        self._state = GestureState()
        self._frame = None
        self._lock = threading.Lock()
        self._events = queue.Queue(maxsize=32)
        self._stop_flag = threading.Event()
        self._lock_request = threading.Event()
        self._thread = None
        self._cap = None
        self._tracker = None

    # ── 외부에서 쓰는 메서드 ──
    def start(self):
        if self.running:
            return self
        self.error = None
        self._stop_flag.clear()
        self._tracker = GestureTracker(self.model_path)
        try:
            self._cap = open_camera(self.camera_index)
        except Exception:
            self._tracker.close()
            self._tracker = None
            raise
        self._thread = threading.Thread(target=self._run, name="GestureInput", daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self._stop_flag.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=3.0)

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def get_state(self):
        """가장 최근 GestureState"""
        return self._state

    def get_event(self, timeout=0.0):
        """쌓인 이벤트를 하나 꺼냄 ("GRIP" / "UNGRIP"). 없으면 None. timeout>0 이면 그만큼 기다림."""
        try:
            if timeout and timeout > 0:
                return self._events.get(timeout=timeout)
            return self._events.get_nowait()
        except queue.Empty:
            return None

    def lock(self):
        """이동을 잠근다. (턴 전환 / 로봇 조종 시작 때) 다음 프레임에 적용된다."""
        self._lock_request.set()

    def clear_events(self):
        """로봇이 동작하는 동안 쌓인 이벤트를 버릴 때 사용"""
        while self.get_event() is not None:
            pass

    def get_frame(self):
        """인식 결과가 그려진 최신 프레임 (BGR numpy 배열 복사본), 아직 없으면 None"""
        with self._lock:
            return None if self._frame is None else self._frame.copy()

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()

    # ── 내부 ──
    def _push_event(self, event):
        try:
            self._events.put_nowait(event)
        except queue.Full:                 # 아무도 안 꺼내가면 오래된 것부터 버림
            try:
                self._events.get_nowait()
            except queue.Empty:
                pass
            self._events.put_nowait(event)

    def _run(self):
        read_fail = 0
        try:
            while not self._stop_flag.is_set():
                ok, frame = self._cap.read()
                if not ok or frame is None:
                    self._tracker.lock()          # 영상이 끊긴 동안 이전 이동 명령이 남지 않게
                    self._state = GestureState(timestamp=time.monotonic())
                    read_fail += 1
                    if read_fail > 50:
                        self.error = "카메라 프레임을 읽을 수 없습니다."
                        break
                    time.sleep(0.02)
                    continue
                read_fail = 0

                if self._lock_request.is_set():
                    self._lock_request.clear()
                    self._tracker.lock()
                if MIRROR:
                    frame = cv2.flip(frame, 1)
                state = self._tracker.process(frame)
                self._state = state
                if state.event:
                    self._push_event(state.event)
                    if self.on_event:
                        try:
                            self.on_event(state.event, state)
                        except Exception as exc:
                            print(f"[gesture] on_event 콜백 오류: {exc}")

                draw_overlay(frame, self._tracker, state)
                with self._lock:
                    self._frame = frame

                if self.show_window:
                    cv2.imshow(self.window_name, frame)
                    key = cv2.waitKey(1) & 0xFF
                    if key in (ord("q"), 27):
                        break
                    if cv2.getWindowProperty(self.window_name, cv2.WND_PROP_VISIBLE) < 1:
                        break
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
        finally:
            self._state = GestureState(timestamp=time.monotonic())   # 종료 시 STOP 상태로
            self._cap.release()
            self._tracker.close()
            if self.show_window:
                try:
                    cv2.destroyWindow(self.window_name)
                    cv2.waitKey(1)
                except cv2.error:
                    pass


def main():
    parser = argparse.ArgumentParser(
        description="손 제스처 입력 테스트 (1초 정지=잠금 해제, 상하좌우=LEFT/RIGHT/UP/DOWN, 모양 전환=GRIP/UNGRIP)")
    parser.add_argument("--camera", type=int, default=CAMERA_INDEX, help="카메라 번호 (기본 0)")
    args = parser.parse_args()

    gi = GestureInput(camera_index=args.camera, show_window=True)
    gi.start()
    print("제스처 인식 시작 - 창에서 q / ESC 로 종료")
    print(f"  주먹/보자기로 {ARM_HOLD_S:g}초 가만히 → 잠금 해제,  그 상태에서 상하좌우 이동")
    print("  잠금 해제 상태에서 주먹으로 바꾸면 GRIP,  주먹에서 보자기로 펴면 바로 UNGRIP\n")

    last = None
    try:
        while gi.running:
            event = gi.get_event(timeout=0.05)
            if event:
                print(f"  [EVENT] {event}")
            st = gi.get_state()
            now = (st.armed, st.gesture, st.move, st.lift, st.depth)
            if now != last:
                print(f"{'ACTIVE' if st.armed else 'LOCKED'}  gesture={st.gesture:5s}  move={st.move:5s}  "
                      f"lift={st.lift:4s}  depth={st.depth:8s}  offset={st.offset:+.2f}  offset_y={st.offset_y:+.2f}")
                last = now
    except KeyboardInterrupt:
        pass
    finally:
        gi.stop()
    if gi.error:
        print(f"[gesture] 오류: {gi.error}")


if __name__ == "__main__":
    main()
