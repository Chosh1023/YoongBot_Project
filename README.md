# YoogBot_Project

협동로봇실습 최종 프로젝트입니다. 노트북 카메라로 손 제스처를 인식해 로봇팔을 조종하고, 공깃돌을 집어 떨어뜨립니다.

현재 저장소에는 **손 제스처 인식 모듈(`gesture_input.py`)** 이 들어 있습니다. 로봇 없이 노트북 카메라만으로 실행해 볼 수 있습니다.

## 준비물

- Python 3.11 (테스트 환경)
- 웹캠 (노트북 내장 카메라 가능)
- 인터넷 연결 (패키지 설치, 첫 실행 시 모델 다운로드)

## 세팅

아래 명령은 Windows PowerShell 기준입니다.

### 1. 저장소 받기

```powershell
git clone https://github.com/Chosh1023/YoogBot_Project.git
```

```powershell
cd YoogBot_Project
```

### 2. 가상환경 만들기

```powershell
py -3.11 -m venv .venv
```

### 3. 패키지 설치

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`mediapipe`, `opencv-python`, `numpy`, `pillow`가 설치됩니다.

## 실행

```powershell
.venv\Scripts\python.exe gesture_input.py
```

- 처음 실행하면 손 인식 모델이 `models/hand_landmarker.task`에 자동으로 다운로드됩니다.
- 카메라 창이 뜨면 손 **하나**를 비춥니다.
- 종료하려면 카메라 창에서 `q` 또는 `ESC`를 누릅니다.
- 시작할 때 터미널에 나오는 MediaPipe의 `INFO` / `WARNING` 로그(`Failed to register engine` 포함)는 인식기 로딩에 지장이 없습니다.

다른 카메라(외장 웹캠 등)를 쓰려면 번호를 지정합니다.

```powershell
.venv\Scripts\python.exe gesture_input.py --camera 1
```

> macOS / Linux에서는 `python3.11 -m venv .venv`로 가상환경을 만들고, `.venv\Scripts\python.exe` 대신 `.venv/bin/python`을 사용합니다.

## 조작 방법

손이 처음 보이면 이동은 **잠겨 있습니다.** 갑자기 로봇이 움직이지 않도록, 손을 가만히 두어 잠금을 풀어야 합니다.

1. **잠금 해제:** 주먹 또는 보자기 모양으로 1초 동안 손을 가만히 둡니다. 그 위치가 기준점이 됩니다.
2. **이동:** 기준점에서 상하좌우로 손을 옮깁니다. 주먹과 보자기 모두 이동할 수 있습니다.
3. **집기 / 놓기:** 잠금이 풀린 상태에서 손 모양을 바꿉니다. 다시 잠기므로 1부터 반복합니다.

| 손동작 (잠금 해제 상태) | 출력 | 로봇 동작 |
|---|---|---|
| 좌우 이동 | `move` = `LEFT` / `RIGHT` / `STOP` | 좌우 이동 |
| 위아래 이동 | `lift` = `UP` / `DOWN` / `STOP` | 높이 조절 |
| 보자기에서 주먹으로 | 이벤트 `GRIP` | 공깃돌 집기 |
| 주먹에서 보자기로 | 이벤트 `UNGRIP` | 그리퍼를 열어 투하 |

- 잠겨 있을 때 손 모양을 바꾸면 이벤트가 발생하지 않습니다.
- 손을 놓치면 바로 잠깁니다. 손 모양이 애매한 상태가 1초 이상 이어져도 잠깁니다.
- 좌우는 카메라를 보는 사람 기준이며, 화면은 거울 모드입니다.
- 위아래로 움직일 공간이 있도록 화면 가운데 근처에서 잠금을 풉니다.
- 좌우와 위아래는 동시에 움직이지 않습니다. 대각선으로 움직이면 더 많이 벗어난 방향 하나만 적용됩니다.
- 화면 오른쪽 위 칸에서 `잠금` → `준비 %` → `이동 가능` 순서를 확인할 수 있습니다.

실행하면 터미널에 다음과 같은 형식으로 출력됩니다.

```text
LOCKED  gesture=OPEN   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
ACTIVE  gesture=OPEN   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
ACTIVE  gesture=OPEN   move=RIGHT  lift=STOP  offset=+0.35  offset_y=+0.02
  [EVENT] GRIP
LOCKED  gesture=FIST   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
```

## 로봇 제어 코드에서 사용하기

```python
from gesture_input import GestureInput

gi = GestureInput(camera_index=0, show_window=True)
gi.start()
try:
    while gi.running:
        event = gi.get_event(timeout=0.05)   # "GRIP" / "UNGRIP" / None
        if event == "GRIP":
            ...                              # 공깃돌 집기 → 투하 높이로 이동
        elif event == "UNGRIP":
            ...                              # 그리퍼 열기

        state = gi.get_state()               # 현재 상태 (GestureState)
        if state.move == "LEFT":
            ...                              # 왼쪽으로 이동 (속도는 state.speed 활용)
        elif state.move == "RIGHT":
            ...                              # 오른쪽으로 이동
        elif state.lift == "UP":
            ...                              # 위로 이동
        elif state.lift == "DOWN":
            ...                              # 아래로 이동
        else:
            ...                              # 정지 (잠금 상태 포함)
finally:
    gi.stop()
```

- 이동 방향은 `move` / `lift`, 속도는 `speed`(0~1)로 판단합니다. `speed`는 데드존 경계에서 0이며 천천히 올라갑니다.
- 로봇 코드는 `state.timestamp`가 오래되면(예: 0.5초) 정지하도록 만듭니다.
- 실물 로봇을 연결할 때는 로봇 제어 코드에서 이동 범위(특히 높이 하한)와 속도를 제한해야 합니다.
- 로봇이 동작하는 동안 쌓인 이벤트는 `gi.clear_events()`로 비울 수 있습니다.
- 영상을 직접 만든 UI에 넣으려면 `show_window=False`로 두고 `gi.get_frame()`을 사용합니다.
- 상태값 전체 설명은 [`gesture_input.py`](gesture_input.py) 상단 주석에 있습니다.

## 인식 기준 조정

기준값은 [`gesture_input.py`](gesture_input.py) 위쪽에 모여 있습니다. 카메라 창 하단의 `r [...]` 값(손가락별 비율)을 보면서 조정합니다.

| 증상 | 조정 |
|---|---|
| 주먹 인식이 잘 안 됨 | `FOLDED_RATIO` 올리기 (기본 0.95) |
| 보자기 인식이 잘 안 됨 | `EXTENDED_RATIO` 내리기 (기본 1.15) |
| 반응이 느림 | `STABLE_FRAMES` 줄이기 (기본 4) |
| 오인식이 잦음 | `STABLE_FRAMES` 늘리기 |
| 좌우 이동이 너무 예민함 | `DEADZONE` 키우기 (기본 0.08) |
| 위아래 이동이 너무 예민함 | `DEADZONE_Y` 키우기 (기본 0.10) |
| 잠금 해제를 기다리기 답답함 | `ARM_HOLD_S` 줄이기 (기본 1.0초) |
| 가만히 있는데도 잠금이 안 풀림 | `ARM_STILL_X` / `ARM_STILL_Y` 키우기 |
| 속도가 너무 빨리 올라감 | `SPEED_RAMP_S` 키우기 (기본 0.8초) |
| 화면 가운데를 이동 기준으로 쓰고 싶음 | `MOVE_REFERENCE = "center"` (가운데에서만 잠금 해제) |

## 문제 해결

| 증상 | 해결 방법 |
|---|---|
| `카메라 0 번을 열 수 없습니다` | 카메라를 쓰는 다른 프로그램(Zoom 등)을 종료하거나 `--camera 1`로 실행합니다. Windows 설정의 카메라 접근 권한도 확인합니다. |
| `ModuleNotFoundError` | `python` 대신 `.venv\Scripts\python.exe`로 실행했는지 확인하고, 패키지 설치 단계를 다시 실행합니다. |
| 모델 다운로드 실패 | [모델 파일](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task)을 직접 받아 `models/hand_landmarker.task`로 저장합니다. |
| 화면 글자가 영어로 나옴 | `pillow` 설치 여부와 한글 폰트(Windows는 맑은 고딕)를 확인합니다. |
