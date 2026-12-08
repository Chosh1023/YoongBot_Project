# 융봇 (YoongBot)

**MediaPipe 손 제스처로 조종하는 협동로봇 게임** · 2026 협동로봇실습 5조

![융봇 표지](docs/slides/01_cover.png)

> 발표 자료 전체: [docs/YoongBot_Presentation.pdf](docs/YoongBot_Presentation.pdf)
> 직접 실행해 보려면 [준비물](#준비물)부터, 코드 구조는 [CODE_GUIDE.md](CODE_GUIDE.md), 로봇 시험 순서는 [TEST_SCENARIO.md](TEST_SCENARIO.md)를 보세요.

## 프로젝트 개요

손 제스처만으로 두산 협동로봇을 조종해, 좌우로 움직이는 바구니에 공깃돌(오브젝트)을 넣는 **2인 턴제 대결 게임**입니다.

| | |
|---|---|
| **무엇을** | 주먹으로 집고 손을 펴서 놓는 직관적인 제스처로 로봇팔을 조작하는 턴제 점수 대결 게임 |
| **어떻게** | 노트북 카메라와 MediaPipe로 손 제스처를 인식하고, 두산 협동로봇과 그리퍼를 제어 |

**사용 기술**: Python, MediaPipe, OpenCV, PyQt6, PySerial, Arduino, Doosan Robotics, DART Studio (DRL)

![프로젝트 개요](docs/slides/02_overview.png)

## 핵심 시스템

### 시스템 구성

노트북의 Python 프로그램(`game_ui.py`)이 중심입니다. 웹캠 영상을 MediaPipe로 인식해 제스처를 판별하고, 게임 화면이 턴과 타이머, 점수를 관리합니다. 로봇은 `robot_server.py`를 거치는 TCP 소켓 통신으로, 컨베이어는 USB 시리얼 통신으로 제어합니다.

```text
웹캠
 └ gesture_input.py        손 모양/위치 → 제스처 상태, GRIP/UNGRIP 이벤트
     └ game_ui.py          게임 진행, 버튼, 점수
         ├ teleop.py       제스처 상태 → "JOG,방향,속도" 명령
         │   └ TCP ─ robot_server.py (중계) ─ TCP ─ main.drl ─ 로봇팔/그리퍼
         └ conveyor_controller.py ─ USB 시리얼 ─ Arduino.ino ─ 스텝모터(바구니)
```

| 파일 | 역할 | 실행 위치 |
|---|---|---|
| `gesture_input.py` | 카메라 손 제스처 인식 | PC (`game_ui.py`가 불러옴) |
| `game_ui.py` | 게임 화면, 점수, 전체 진행 | PC |
| `teleop.py` | 제스처 상태를 로봇 명령으로 변환 | PC (`game_ui.py`가 불러옴) |
| `robot_server.py` | UI와 로봇을 잇는 TCP 중계 서버 | PC |
| `DartStudio_Project/main.drl` | 로봇팔 / 그리퍼 제어 | 로봇 컨트롤러 (DART Studio) |
| `conveyor_controller.py` | Arduino 시리얼 통신 | PC (`game_ui.py`가 불러옴) |
| `Arduino/Arduino.ino` | 컨베이어 스텝모터 제어 | Arduino Nano |
| `game_state.py`, `screens.py`, `hud.py`, `bgm.py` | 점수·단계, 화면, HUD, 소리 | PC (`game_ui.py`가 불러옴) |

제스처 인식과 게임 화면은 로봇 없이도 실행해 볼 수 있습니다.

![시스템 구성](docs/slides/03_system.png)

### 제스처와 로봇 동작

| 제스처 | 로봇 동작 |
|---|---|
| 주먹 쥐기 (보자기 → 주먹) | Grip: 그리퍼를 닫아 공깃돌 집기 |
| 손 펴기 (주먹 → 보자기) | Ungrip: 그리퍼를 열어 공깃돌 놓기 |
| 손 위치 이동 | 기준점에서 손 위치에 따라 로봇팔 상하좌우 이동 |

오동작을 막기 위해 처음에는 이동이 **잠겨 있고**, 주먹이나 보자기 모양으로 **1초 동안 가만히 두어야** 풀립니다. 자세한 조작은 아래 [조작 방법](#조작-방법)을 보세요.

![제스처와 로봇 동작 매핑](docs/slides/04_gesture.png)

### 아두이노 컨베이어

바구니를 실은 벨트가 좌우로 왕복 이동합니다.

- **구성**: 아두이노 나노쉴드(ATmega328), TB6000 스테핑모터 드라이버
- **속도**: 1~3단계 (게임 단계에 따라 올라감)
- **연동**: 게임 화면이 PySerial로 아두이노에 직접 연결하며, 턴이 시작되면 로봇팔과 함께 동작합니다. 통신이 2초 이상 끊기면 아두이노가 스스로 멈춥니다(워치독).

![아두이노 컨베이어](docs/slides/05_conveyor.png)

## 플레이 방식

1. **턴 시작**: 참가자가 손을 흔들면 로봇과 컨베이어가 시작합니다.
2. **집기**: 주먹을 쥐어 공깃돌 집기
3. **놓기**: 움직이는 바구니에 맞춰 손 펴기
4. **득점**: 바구니 안에 떨어뜨리면 성공
5. **승부**: 참가자가 번갈아 플레이하며, 먼저 3단계를 모두 성공한 참가자가 승리

| 플레이 인원 | 제한시간 | 스코어 |
|---|---|---|
| 2인 턴제 대결 | 한 차례 100초 | 성공 횟수 (단계 통과 수) |

![플레이 방식](docs/slides/06_play.png)

## UI/UX 화면 구성

게임 화면에는 카메라 뷰(손 인식 결과 실시간 표시), 현재 인식된 제스처(Grip / Release), 남은 시간과 현재 플레이어, 1P / 2P 점수가 표시됩니다.

![게임 화면 구성](docs/slides/07_ui.png)

화면 흐름은 아래 [게임 화면 흐름](#게임-화면-흐름)에서 표로 설명합니다.

![화면 흐름](docs/slides/08_flow.png)

## 팀과 협업

| 이름 | 담당 | 주요 작업 |
|---|---|---|
| 조성호 | 제스처 인식 | `gesture_input` 구현 |
| 우다현, 백서영 | 게임 UI | `game_ui.py` 구현 |
| 박기홍 | 로봇 제어 및 통합 | 시스템 통합 및 로봇 움직임 구현 |
| 민경준 | 하드웨어 및 컨베이어 | 컨베이어 벨트 시스템 구현 |

![역할 분담](docs/slides/09_roles.png)

기능마다 브랜치를 나눠 개발하고 Pull Request로 `main`에 병합했습니다. PR은 각자 로컬에서 실행해 보고 피드백을 남긴 뒤 병합합니다.

![협업 방식](docs/slides/10_collaboration.png)

### 개발 과정

| 날짜 | 단계 | 내용 |
|---|---|---|
| 12.01 | 기획 · 설계 | 게임 규칙과 시스템 구조 결정 |
| 12.05 | 제스처 인식 | `gesture_input` 구현 |
| 12.06 | 게임 UI | `game_ui.py` · 카메라 뷰 연동 |
| 12.07 | 로봇 연동 | 로봇 동작 구현 |
| 12.07 | 통합 테스트 | 통합 테스트 |

![개발 과정](docs/slides/11_process.png)

## 데모

[![데모 영상 보기](docs/slides/12_demo.png)](https://drive.google.com/file/d/1x9yc7iWOYZsecTY3X73fh1jiLcF-yn8F/view?usp=sharing)

▶ 이미지를 누르면 데모 영상을 볼 수 있습니다.

<!-- 데모 영상 링크를 여기에 추가하세요 -->

---

## 준비물

- Python 3.11 (테스트 환경)
- 웹캠 (노트북 내장 카메라 가능)
- 인터넷 연결 (패키지 설치, 첫 실행 시 모델 다운로드)

## 세팅

아래 명령은 Windows PowerShell 기준입니다.

### 1. 저장소 받기

```powershell
git clone https://github.com/Chosh1023/YoongBot_Project.git
```

```powershell
cd YoongBot_Project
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
3. **집기 / 놓기:** 손 모양을 바꾸면 바로 반응합니다. 잠금은 유지되므로 다시 기다리지 않습니다.

| 손동작 (잠금 해제 상태) | 출력 | 로봇 동작 |
|---|---|---|
| 좌우 이동 | `move` = `LEFT` / `RIGHT` / `STOP` | 좌우 이동 |
| 위아래 이동 | `lift` = `UP` / `DOWN` / `STOP` | 높이 조절 |
| **숫자 1** (검지만 펴기) | `depth` = `FORWARD` | 앞으로 (-X) |
| **숫자 2** (검지, 중지) | `depth` = `BACKWARD` | 뒤로 (+X) |
| 보자기에서 주먹으로 (잠금 해제 상태에서만) | 이벤트 `GRIP` | 공깃돌 집기 |
| 주먹에서 보자기로 (잠겨 있어도) | 이벤트 `UNGRIP` | 그리퍼를 열어 투하 |
| 손을 펴고 좌우로 흔들기 | `wave_start` = 시작 시각 | 게임 시작 신호 |

- 처음 보이는 손이 주먹이어도 `GRIP`은 발생하지 않습니다.
- 놓기는 2프레임, 그 밖의 손 모양은 4프레임 만에 확정됩니다.
- 손을 놓치면 바로 잠깁니다. 손 모양이 애매한 상태가 1초 이상 이어져도 잠깁니다.
- 좌우는 카메라를 보는 사람 기준이며, 화면은 거울 모드입니다.
- 위아래로 움직일 공간이 있도록 화면 가운데 근처에서 잠금을 풉니다.
- 좌우와 위아래는 동시에 움직이지 않습니다. 대각선으로 움직이면 더 많이 벗어난 방향 하나만 적용됩니다.
- 앞뒤(1, 2)도 잠금을 푼 뒤에만 됩니다. 손 위치는 상관없고, 모양을 유지하는 동안 움직입니다.
- 화면 오른쪽 위 칸에서 `잠금` → `준비 %` → `이동 가능` 순서를 확인할 수 있습니다.

실행하면 터미널에 다음과 같은 형식으로 출력됩니다.

```text
LOCKED  gesture=OPEN   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
ACTIVE  gesture=OPEN   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
ACTIVE  gesture=OPEN   move=RIGHT  lift=STOP  offset=+0.35  offset_y=+0.02
  [EVENT] GRIP
ACTIVE  gesture=FIST   move=STOP   lift=STOP  offset=+0.00  offset_y=+0.00
```

## 게임 + 로봇 조종

### 로봇을 움직이기 전에 (`dart_studio.py` 위쪽 설정)

1. `SERVER_IP`를 `robot_server.py`를 실행하는 PC의 IP로 바꿉니다.
2. `START_POS`를 실측해서 바꿉니다. 로봇팔이 닿는 끝에서는 오류 없이 멈춥니다(`ARM_REACH`). 아래로는 TCP 높이 70 mm(`FLOOR_Z`)에서 멈춥니다. 그리퍼 손가락 방향은 `TOOL_ANGLE`(기본 90°)로 정합니다. **이동 범위 제한은 지금 꺼져 있습니다**(`USE_LIMITS = False`). 켜려면 `True`로 바꾸고 `X_MIN` ~ `Z_MAX`를 실측합니다.
3. 자동 집기를 쓰려면 `PICK_POS`를 실측하고 `USE_AUTO_PICK = True`로 바꿉니다.
4. DART Studio 가상 모드에서 방향과 정지를 확인한 뒤 `ENABLE_MOTION_AFTER_VALIDATION = True`로 바꿉니다.

5. 전체 속도는 `SPEED_SCALE`(기본 0.6 = 60%)로 조절합니다. 실물 로봇의 첫 시험은 0.3으로 낮춥니다.

비상정지 버튼과 두산 컨트롤러의 안전 설정(Safety Zone, TCP 속도 제한)을 함께 사용합니다.
**실행 전에 [동작 검토 시나리오](TEST_SCENARIO.md)를 순서대로 확인하세요.**

### 실행 순서

터미널 두 개를 사용합니다. Quiz_5의 `server.py`는 같은 포트를 쓰므로 꺼 둡니다.

```powershell
.venv\Scripts\python.exe robot_server.py
```

```powershell
.venv\Scripts\python.exe game_ui.py
```

1. DART Studio에서 `dart_studio.py`를 실행합니다. 움직임이 허용된 상태면 **로봇이 바로 HOME으로 이동한 뒤** 서버에 접속합니다.
2. 게임 화면에서 **연결**(서버 IP 기본값 `192.168.137.50`)을 눌러 서버와 로봇이 초록색인지 확인합니다.
3. **▶ 게임 시작**을 누릅니다. 관리자 모드는 필요 없고, 카메라가 꺼져 있으면 함께 켜집니다.

### 게임 진행

1. 참가자가 **손을 펴고 좌우로 흔들면** 로봇이 시작 위치로 이동하고, 이어서 컨베이어가 움직입니다.
2. 손을 1초 가만히 둔 뒤 조종합니다. 한 차례 제한 시간은 **100초**이며(`game_ui.py`의 `PLAY_TIME_S`), 지나면 `TIME OVER`로 실패 처리됩니다.
3. **✓ 성공(S)** 또는 **✕ 실패(F)** 를 누르면 로봇이 멈추고 HOME으로 돌아옵니다. 점수는 바구니가 HOME에 돌아온 뒤 확정됩니다.
4. 3초 교대 시간 뒤 다음 참가자가 손을 흔들면 시작합니다.
5. 단계(1~3)는 참가자마다 따로 올라가며, **먼저 3단계를 모두 성공한 참가자가 승리**합니다. 승자가 정해지면 결과 화면이 나옵니다.

차례를 넘기지 않고 멈추려면 **■ 정지** 또는 `Esc`를 누릅니다.

### 게임 화면 흐름

`game_ui.py`를 실행하면 **시작 화면 → 플레이어 입장 → 게임 → 결과 화면** 순서로 진행됩니다. 화면은 [`screens.py`](screens.py)에 있습니다.

| 화면 | 내용 | 넘어가기 |
|---|---|---|
| 시작 | 제목, 서버·로봇·카메라 연결 상태, 조작법 | **손 흔들기** / Enter / ▶ 게임 시작. 오른쪽 아래 **관리자 화면**은 입장 없이 바로 게임 화면 |
| 플레이어 입장 | 카메라 앞 동그라미에 얼굴을 맞추면 3, 2, 1, 찰칵! 사진과 이름으로 입장 | 한 명씩 **손 흔들기** / Space / 📸 버튼. 모두 입장하면 손 흔들기나 **게임 시작** |
| 게임 | 배너와 점수판에 참가자 사진 표시. 바로 첫 참가자의 손 흔들기를 기다림 | 위쪽 🏠 처음 화면 / 👥 플레이어 입장 |
| 결과 | 우승자 사진에 왕관, 꽃가루, 단계별 통과 기록 | 다시 하기 (같은 플레이어) / 새 플레이어 / 처음으로 / 점수판 보기 |

- 참가자 사진은 임시 폴더에만 저장하고, 프로그램을 닫으면 지웁니다.
- 예전처럼 게임 화면으로 바로 시작하려면 `game_ui.py`의 `SHOW_TITLE_SCREEN = False`로 바꿉니다.
- 제목과 문구는 `screens.py` 위쪽 `GAME_TITLE`, `GAME_SUBTITLE`, 카운트다운은 `COUNTDOWN_S`에서 바꿉니다.

### 배경음악

- 손을 흔들어 턴이 시작되면 '쿵' 효과음과 함께 긴장감 있는 배경음악이 반복됩니다. 단계가 오를수록 빨라집니다(124 / 138 / 152 BPM).
- 한 턴(로봇 출발 ~ HOME 복귀) 동안 이어지고, 정지하거나 다음 사람 차례가 되면 멈춥니다. 누군가 3단계를 모두 통과하면 팡파르가 나옵니다.
- 시작 / 입장 화면에서는 밝은 대기 음악이 나오고, 사진을 찍을 때 카운트다운 '삐', '찰칵', 입장 '띠링' 효과음이 납니다.
- 화면 위쪽 **🔊 음악** 버튼으로 끄고 켭니다.
- 음악은 [`bgm.py`](bgm.py)가 직접 합성해 처음 실행할 때 `sounds/` 폴더에 만듭니다(저작권 걱정 없음). 음량은 `BGM_VOLUME`, 다른 음악은 `CUSTOM_BGM`에 WAV 경로를 넣습니다.
- 소리만 미리 들어 보려면 `.venv\Scripts\python.exe bgm.py`로 파일을 만든 뒤 `sounds` 폴더의 WAV를 엽니다.

라운드별 설정은 [`game_ui.py`](game_ui.py) 위쪽에 있습니다.

| 설정 | 기본값 (1 / 2 / 3단계) | 뜻 |
|---|---|---|
| `STAGE_ROBOT_RATE` | 0.7 / 0.85 / 1.0 | 로봇 조종 속도 비율. 최고 속도는 `dart_studio.py`가 정합니다 |

`Esc`(게임 창, 관중 화면), 정지 버튼, 턴 변경, 카메라 끄기, 창 닫기로 조종이 멈춥니다.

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
| 손 흔들기가 잘 안 됨 / 너무 쉽게 됨 | `WAVE_AMPLITUDE` 내리기 / 올리기 (기본 0.06) |
| 반응이 느림 | `STABLE_FRAMES` 줄이기 (기본 4) |
| 오인식이 잦음 | `STABLE_FRAMES` 늘리기 |
| 숫자 1, 2 인식이 잘 안 됨 | `SIGN_FOLDED_RATIO` 올리기 (기본 1.0) |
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
