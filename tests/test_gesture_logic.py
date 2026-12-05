"""
제스처 판정 로직 테스트 (카메라 / 모델 파일 없이 실행)

  실행 :  python tests/test_gesture_logic.py      (pytest 로 돌려도 됨)

  가짜 손 랜드마크를 만들어 GestureTracker 에 넣고
  GRIP / UNGRIP 이벤트, 흔들림 제거, 좌우 이동, 손 사라짐 처리를 확인한다.
  판정 기준값(FOLDED_RATIO, DEADZONE 등)이나 상태 전이 로직을 고친 뒤 돌려 보면 된다.
  (기준값을 바꿔도 통과하도록 테스트 입력은 기준값에서 계산해서 만든다)
"""
import os
import sys
from types import SimpleNamespace as NS

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gesture_input as g  # noqa: E402

FPS = 30
PIP_DIST = 0.13                           # 손목 ~ 둘째마디 거리 (m)
NO_HAND = NS(hand_landmarks=[], hand_world_landmarks=[])
SETTLE = 10                               # 손 x 좌표 평활(SMOOTHING)이 수렴할 만큼의 프레임 수


def make_hand(shape, x=0.5):
    """shape: FIST / OPEN / HALF(애매함). 손바닥 중심이 화면 x 에 오는 가짜 손"""
    ratio = {
        "FIST": g.FOLDED_RATIO * 0.7,
        "OPEN": g.EXTENDED_RATIO * 1.15,
        "HALF": (g.FOLDED_RATIO + g.EXTENDED_RATIO) / 2,
    }[shape]
    world = [NS(x=0.0, y=0.0, z=0.0) for _ in range(21)]
    image = [NS(x=x, y=0.8, z=0.0) for _ in range(21)]
    for f, (tip, pip) in enumerate(g.FINGER_TIP_PIP):
        world[pip] = NS(x=0.0, y=-PIP_DIST, z=0.0)
        world[tip] = NS(x=0.0, y=-PIP_DIST * ratio, z=0.0)
        image[pip] = NS(x=x + (f - 1.5) * 0.03, y=0.8 - PIP_DIST, z=0.0)
        image[tip] = NS(x=x + (f - 1.5) * 0.03, y=0.8 - PIP_DIST * ratio, z=0.0)
    return NS(hand_landmarks=[image], hand_world_landmarks=[world])


class FakeLandmarker:
    def __init__(self):
        self.result = NO_HAND

    def detect_for_video(self, image, timestamp_ms):
        return self.result

    def close(self):
        pass


class Sim:
    """가짜 카메라 : 같은 손을 n 프레임 동안 넣고 마지막 상태를 돌려준다"""

    def __init__(self):
        self.fake = FakeLandmarker()
        self.tracker = g.GestureTracker(landmarker=self.fake)
        self.frame = np.zeros((480, 640, 3), np.uint8)
        self.now = 100.0
        self.events = []

    def feed(self, result, frames=1):
        self.fake.result = result
        state = None
        for _ in range(frames):
            self.now += 1 / FPS
            state = self.tracker.process(self.frame, self.now)
            if state.event:
                self.events.append(state.event)
        return state

    def grip_at(self, x=0.5):
        """보자기 → 주먹 으로 GRIP 을 만들고 손 위치를 안정시킨다"""
        self.feed(make_hand("OPEN", x), g.STABLE_FRAMES + SETTLE)
        return self.feed(make_hand("FIST", x), g.STABLE_FRAMES + SETTLE)


def lost_frames():
    return int(g.LOST_TIMEOUT_S * FPS) + 5


def test_classify_hand():
    assert g.classify_hand(make_hand("FIST").hand_world_landmarks[0])[0] == "FIST"
    assert g.classify_hand(make_hand("OPEN").hand_world_landmarks[0])[0] == "OPEN"
    assert g.classify_hand(make_hand("HALF").hand_world_landmarks[0])[0] == "UNKNOWN"


def test_debounce_then_grip():
    sim = Sim()
    s = sim.feed(make_hand("OPEN"), g.STABLE_FRAMES + 2)
    assert s.gesture == "OPEN" and sim.events == []            # 처음 보자기는 이벤트 없음
    s = sim.feed(make_hand("FIST"), g.STABLE_FRAMES - 1)
    assert s.gesture == "OPEN" and sim.events == []            # 아직 확정 전
    s = sim.feed(make_hand("FIST"), 1)
    assert s.gesture == "FIST" and s.event == "GRIP" and sim.events == ["GRIP"]


def test_single_wrong_frame_is_ignored():
    sim = Sim()
    sim.grip_at()
    sim.feed(make_hand("OPEN"), g.STABLE_FRAMES - 1)           # 잠깐 보자기로 오인식
    s = sim.feed(make_hand("FIST"), 3)
    assert s.gesture == "FIST" and sim.events == ["GRIP"]


def test_half_open_hand_keeps_fist():
    sim = Sim()
    sim.grip_at()
    s = sim.feed(make_hand("HALF"), 20)
    assert s.gesture == "FIST" and sim.events == ["GRIP"]


def test_fist_to_open_gives_ungrip():
    sim = Sim()
    sim.grip_at()
    s = sim.feed(make_hand("OPEN"), g.STABLE_FRAMES)
    assert s.gesture == "OPEN" and sim.events == ["GRIP", "UNGRIP"]


def test_move_right_left_with_hysteresis():
    sim = Sim()
    anchor = 0.5
    s = sim.grip_at(anchor)
    assert s.move == "STOP" and s.offset == 0.0

    s = sim.feed(make_hand("FIST", anchor + g.DEADZONE + 0.04), SETTLE)
    assert s.move == "RIGHT" and s.offset > 0
    between = anchor + (g.DEADZONE + g.DEADZONE_RELEASE) / 2
    s = sim.feed(make_hand("FIST", between), SETTLE)
    assert s.move == "RIGHT"                                   # 데드존 안쪽이지만 해제선 밖 → 유지
    s = sim.feed(make_hand("FIST", anchor + g.DEADZONE_RELEASE / 2), SETTLE)
    assert s.move == "STOP"

    s = sim.feed(make_hand("FIST", anchor - g.DEADZONE - 0.04), SETTLE)
    assert s.move == "LEFT" and s.offset < 0
    s = sim.feed(make_hand("FIST", anchor - 1.0), SETTLE)
    assert s.offset == -1.0                                    # ±1 로 잘림


def test_open_hand_never_moves():
    sim = Sim()
    sim.feed(make_hand("OPEN", 0.5), g.STABLE_FRAMES + SETTLE)
    s = sim.feed(make_hand("OPEN", 0.9), SETTLE)
    assert s.move == "STOP" and s.offset == 0.0


def test_short_hand_loss_keeps_fist_without_new_grip():
    sim = Sim()
    x = 0.5 - g.DEADZONE - 0.04
    sim.grip_at(0.5)
    sim.feed(make_hand("FIST", x), SETTLE)
    s = sim.feed(NO_HAND, 3)
    assert not s.hand and s.gesture == "FIST" and s.move == "STOP"   # 손이 안 보이면 즉시 정지
    s = sim.feed(make_hand("FIST", x), SETTLE)
    assert s.move == "LEFT" and sim.events == ["GRIP"]                # 돌아와도 GRIP 다시 안 나옴


def test_long_hand_loss():
    sim = Sim()
    sim.grip_at()
    s = sim.feed(NO_HAND, lost_frames())
    assert s.gesture == "NONE"
    s = sim.feed(make_hand("FIST"), g.STABLE_FRAMES + 2)
    assert s.gesture == "FIST" and sim.events == ["GRIP"]             # 주먹으로 복귀 : 이벤트 없음
    sim.feed(NO_HAND, lost_frames())
    s = sim.feed(make_hand("OPEN"), g.STABLE_FRAMES)
    assert sim.events == ["GRIP", "UNGRIP"]                           # 주먹 → (사라짐) → 보자기 : UNGRIP


def test_overlay_draws_without_error():
    sim = Sim()
    sim.grip_at()
    s = sim.feed(make_hand("FIST", 0.7), 3)
    frame = np.zeros((480, 640, 3), np.uint8)
    g.draw_overlay(frame, sim.tracker, s)
    assert frame.any()


if __name__ == "__main__":
    tests = [(name, fn) for name, fn in globals().items() if name.startswith("test_") and callable(fn)]
    for name, fn in tests:
        fn()
        print("ok   ", name)
    print(f"\n{len(tests)}개 테스트 모두 통과")
