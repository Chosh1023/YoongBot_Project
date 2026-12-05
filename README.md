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

| 손동작 | 출력 | 로봇 동작 |
|---|---|---|
| 주먹 쥐기 | 이벤트 `GRIP` | 공깃돌을 집고 투하 높이로 이동 |
| 주먹에서 보자기로 펴기 | 이벤트 `UNGRIP` | 그리퍼를 열어 투하 |
| 주먹 쥔 채 좌우 이동 | `move` = `LEFT` / `RIGHT` / `STOP` | 좌우 이동 |
| 주먹 쥔 채 위아래 이동 | `lift` = `UP` / `DOWN` / `STOP` | 높이 조절 |

- 좌우는 카메라를 보는 사람 기준이며, 화면은 거울 모드입니다.
- 이동의 기준점은 주먹이 확정된 순간의 손 위치입니다. 위아래로 움직일 공간이 있도록 화면 가운데 근처에서 주먹을 쥡니다.
- 손을 0.5초 이상 놓쳤다가 다시 주먹이 인식되면 그 위치가 새 기준점이 됩니다.
- 좌우와 위아래는 동시에 움직이지 않습니다. 대각선으로 움직이면 더 많이 벗어난 방향 하나만 적용됩니다.
- 같은 손 모양이 4프레임 연속으로 인식되어야 확정됩니다.
- 손이 화면에서 사라지면 `move`와 `lift`가 즉시 `STOP`이 됩니다.

실행하면 터미널에 다음과 같은 형식으로 출력됩니다.

```text
  [EVENT] GRIP
gesture=FIST   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
gesture=FIST   move=RIGHT  lift=STOP  offset=+0.35  offset_y=+0.02
gesture=FIST   move=STOP   lift=UP    offset=+0.03  offset_y=+0.40
  [EVENT] UNGRIP
gesture=OPEN   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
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
            ...                              # 왼쪽으로 이동
        elif state.move == "RIGHT":
            ...                              # 오른쪽으로 이동
        elif state.lift == "UP":
            ...                              # 위로 이동
        elif state.lift == "DOWN":
            ...                              # 아래로 이동
finally:
    gi.stop()
```

- 이동 방향은 `move` / `lift`로 판단합니다. `offset` / `offset_y`는 속도 조절용이며, `STOP`인 방향에도 값이 들어 있습니다.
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
| 화면 가운데를 이동 기준으로 쓰고 싶음 | `MOVE_REFERENCE = "center"` |

## 문제 해결

| 증상 | 해결 방법 |
|---|---|
| `카메라 0 번을 열 수 없습니다` | 카메라를 쓰는 다른 프로그램(Zoom 등)을 종료하거나 `--camera 1`로 실행합니다. Windows 설정의 카메라 접근 권한도 확인합니다. |
| `ModuleNotFoundError` | `python` 대신 `.venv\Scripts\python.exe`로 실행했는지 확인하고, 패키지 설치 단계를 다시 실행합니다. |
| 모델 다운로드 실패 | [모델 파일](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task)을 직접 받아 `models/hand_landmarker.task`로 저장합니다. |
| 화면 글자가 영어로 나옴 | `pillow` 설치 여부와 한글 폰트(Windows는 맑은 고딕)를 확인합니다. |
