# YoogBot_Project

협동로봇실습 최종 프로젝트입니다. 손 제스처로 두산로보틱스 로봇팔을 조종하는 공기놀이 게임이에요.

노트북 카메라로 손 제스처를 인식해 로봇팔을 움직여요. 로봇팔이 고정된 위치의 공깃돌을 집으면, 플레이어는 좌우로 움직이는 바구니 위에서 타이밍을 맞춰 떨어뜨려요. 제한시간 안에 공깃돌을 많이 넣으면 이기는 게임입니다.

## 구성

| 파일 | 내용 | 상태 |
|---|---|---|
| `gesture_input.py` | 카메라 + MediaPipe 손 제스처 인식 → 로봇 제어용 이벤트·상태값 | 완료 |
| `tests/test_gesture_logic.py` | 제스처 판정 로직 테스트 (카메라 없이 실행) | 완료 |
| 로봇 제어 | 제스처 이벤트·상태값을 받아 로봇팔 동작 | 예정 |

## 설치

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

손 인식 모델(`models/hand_landmarker.task`, 약 8MB)은 처음 실행할 때 자동으로 다운로드돼요.

## 제스처 인식 실행 (단독 테스트)

```bash
python gesture_input.py            # 다른 카메라를 쓰려면 --camera 1
```

카메라 창 상단의 상태 바에서 인식 결과를 확인할 수 있어요. 종료는 창에서 `q` 또는 `ESC`를 누르면 돼요.

| 칸 | 표시 |
|---|---|
| 손 인식 | 손 인식 여부, 판정 진행도 (`주먹 판정 중 2/4`) |
| 주먹 · GRIP | 주먹이 확정되면 빨간색 |
| 보자기 · UNGRIP | 보자기가 확정되면 초록색 |
| 좌우 이동 | 주먹 상태에서 좌우로 움직이면 주황색 (`◀ 왼쪽` / `오른쪽 ▶`) |

## 제스처 규칙

| 제스처 | 출력 | 로봇 동작 |
|---|---|---|
| 주먹 쥠 | 이벤트 `"GRIP"` | 공깃돌을 집고 투하 높이로 이동 |
| 보자기 | 이벤트 `"UNGRIP"` | 그리퍼 열기 (투하) |
| 주먹 쥔 채 좌우 이동 | `state.move` = `"LEFT"` / `"RIGHT"` / `"STOP"` | 좌우 이동 |

- **이벤트:** 제스처가 바뀌는 순간 한 번만 발생해요. 손이 잠깐 화면 밖으로 나갔다가 같은 제스처로 돌아오면 다시 발생하지 않아요.
- **오인식 방지:** 같은 손 모양이 4프레임 연속 나와야 제스처로 확정돼요.
- **좌우 기준점:** 주먹을 쥔 순간의 손 위치예요. 화면 폭의 8% 이상 벗어나면 LEFT/RIGHT가 돼요. 좌우는 카메라를 보는 사람 기준이에요.
- **손이 안 보이면:** `move`는 바로 `STOP`이 되고, 0.5초가 지나면 `gesture`가 `NONE`이 돼요.

## 로봇 제어 코드에서 쓰는 법

```python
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

        st = gi.get_state()
        if st.move == "LEFT":
            ...                           # 왼쪽으로 이동 (속도는 abs(st.offset) 활용 가능)
        elif st.move == "RIGHT":
            ...
finally:
    gi.stop()
```

| 메서드 | 용도 |
|---|---|
| `get_event(timeout)` | GRIP/UNGRIP 이벤트를 큐에서 하나 꺼내요. 로봇이 동작 중이어도 이벤트가 사라지지 않아요. |
| `get_state()` | 가장 최근 상태(`GestureState`)를 돌려줘요. |
| `clear_events()` | 로봇 동작 중에 쌓인 이벤트를 버려요. |
| `get_frame()` | 인식 화면이 그려진 BGR 이미지예요. PyQt UI에 넣을 때 `show_window=False`와 함께 써요. |

`GestureState` 필드는 다음과 같아요.

| 필드 | 값 |
|---|---|
| `hand` | 손이 보이는지 (`True` / `False`) |
| `gesture` | `"NONE"` / `"OPEN"` / `"FIST"` |
| `move` | `"STOP"` / `"LEFT"` / `"RIGHT"` (주먹일 때만 LEFT/RIGHT) |
| `offset` | 기준점 대비 좌우 이동량 -1.0 ~ +1.0 (오른쪽이 +) |
| `hand_x` | 화면상 손 위치 0.0(왼쪽) ~ 1.0(오른쪽), 손이 없으면 `None` |
| `event` | 이번 프레임의 이벤트 `"GRIP"` / `"UNGRIP"` / `None` |

## 테스트

```bash
python tests/test_gesture_logic.py
```

카메라나 모델 파일 없이 가짜 손 데이터로 이벤트, 오인식 방지, 좌우 이동, 손 사라짐 처리를 확인해요. 판정 기준값이나 로직을 고친 뒤에 돌려 보세요.

## 판정 기준 조정

기준값은 `gesture_input.py` 위쪽에 모여 있어요. 화면 하단의 `r [...]` 값(손가락별 접힘 비율)을 보면서 조정하면 돼요.

| 증상 | 조정 |
|---|---|
| 주먹 인식이 잘 안 됨 | `FOLDED_RATIO`를 올림 (0.95 → 1.0) |
| 보자기 인식이 잘 안 됨 | `EXTENDED_RATIO`를 내림 (1.15 → 1.1) |
| 반응이 느림 / 오인식이 잦음 | `STABLE_FRAMES`를 줄임 / 늘림 (기본 4) |
| 좌우 이동이 너무 예민함 | `DEADZONE`을 키움 (0.08 → 0.12) |
| 쥔 위치 대신 화면 가운데를 기준으로 | `MOVE_REFERENCE = "center"` |
