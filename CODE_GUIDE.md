# YoongBot 코드 가이드 · 리뷰

기준: `63d0879` + 아직 커밋하지 않은 `game_ui.py` 수정(단축키, 점수 삭제 확인, 확인 창 색).
`파일:숫자`는 줄 번호입니다.

---

## 0. 이것부터 외우기

1. **DART Studio가 실행하는 파일은 `DartStudio_Project/main.drl`** 입니다. `dart_studio.py`는 `ENABLE_MOTION_AFTER_VALIDATION`만 `False`인 사본이고, 고쳐도 로봇에 반영되지 않습니다.
2. **로봇은 PC에 "접속하러 오는" 쪽**입니다. `main.drl`이 PC의 `robot_server.py`(포트 20000)에 접속합니다. `SERVER_IP`는 로봇 IP가 아니라 **PC IP**입니다.
3. **`Run`을 누르면 서버 접속 전에 로봇이 바로 HOME으로 움직입니다.** 게임의 Esc로 멈출 수 없습니다.
4. 로봇은 PC에서 **0.3초** 동안 아무것도 안 오면 스스로 멈춥니다. 그래서 PC는 정지 중에도 0.1초마다 `JOG,STOP`을 보냅니다.
5. 컨베이어는 로봇과 별개입니다. **GUI가 USB 시리얼로 Arduino를 직접** 제어합니다.

## 1. 전체 구조

```text
웹캠
 └ gesture_input.py        손 모양/위치 → GestureState, GRIP/UNGRIP 이벤트
     └ game_ui.py          게임 진행(단계 상태), 버튼, 점수
         ├ teleop.py       GestureState → "JOG,방향,속도" 문자열 (0.1초마다)
         │   └ TCP ─ robot_server.py (중계) ─ TCP ─ main.drl ─ 로봇팔/그리퍼
         └ conveyor_controller.py ─ USB 115200 ─ Arduino.ino ─ 스텝모터(바구니)
```

| 파일 | 역할 | 실행 위치 |
|---|---|---|
| `DartStudio_Project/main.drl` | 로봇팔 / 그리퍼 제어 | 로봇 컨트롤러 (DART Studio) |
| `robot_server.py` | GUI와 로봇 사이 중계 | PC (터미널 1) |
| `game_ui.py` | 게임 화면과 전체 진행 | PC (터미널 2) |
| `gesture_input.py` | 손 인식 (MediaPipe) | `game_ui.py`가 불러옴 |
| `teleop.py` | 손 상태 → 로봇 명령 | `game_ui.py`가 불러옴 |
| `game_state.py` | 점수, 단계, 승자 | `game_ui.py`가 불러옴 |
| `conveyor_controller.py` | Arduino 시리얼 통신 | `game_ui.py`가 불러옴 |
| `screens.py` / `hud.py` / `bgm.py` | 시작·입장·결과 화면 / 게임 HUD / 소리 | `game_ui.py`가 불러옴 |
| `Arduino/Arduino.ino` | 컨베이어 모터 | Arduino Nano |
| `conveyor_test.py` / `gripper_test.py` | 컨베이어 / 그리퍼 단독 시험 | PC / DART Studio |
| `turn_flow.py`, `dart_studio.py` | **지금은 안 씀** / 사본 | – |

## 2. 손동작 → 코드 → 로봇

모든 이동은 **잠금 해제(주먹이나 보자기로 1초 정지)** 뒤에만 됩니다.

| 손동작 | 판정 (`gesture_input.py`) | PC가 보내는 줄 | 로봇 처리 (`main.drl`) | 로봇 동작 |
|---|---|---|---|---|
| 1초 가만히 | `_update_arming` :477 | `JOG,STOP,0.00` | :413 → `jog` :214 → `halt` | 정지, 현재 손 위치가 기준점 |
| 손을 오른쪽 | `decide_move` :226 | `JOG,RIGHT,속도` | `DIRECTION` :62 | **+Y** |
| 손을 왼쪽 | `decide_move` :226 | `JOG,LEFT,속도` | :63 | **−Y** |
| 손을 위 | `decide_lift` :235 | `JOG,UP,속도` | :64 | **+Z** |
| 손을 아래 | `decide_lift` :235 | `JOG,DOWN,속도` | :65, 바닥 :245 | **−Z** (70 mm에서 정지) |
| 숫자 1 (검지) | `depth_sign` :189 | `JOG,FORWARD,속도` | :66 | **−X** (베이스 쪽) |
| 숫자 2 (검지+중지) | `depth_sign` :189 | `JOG,BACKWARD,속도` | :67 | **+X** (베이스에서 멀리) |
| 보자기 → 주먹 | `_update_gesture` :519 | `GRIP` | :404 → `close_gripper` :311 | 툴 출력 1 ON (닫기) |
| 주먹 → 보자기 | `_update_gesture` :517 | `UNGRIP` | :411 → `open_gripper` :321 | 툴 출력 2 ON (열기) |
| 손 치우기 | `process` :390 (잠금) | `JOG,STOP,0.00` | `halt` :149 | 정지 |
| 손 흔들기 | `_update_wave` :444 | (로봇에 직접 안 보냄) | – | GUI가 턴을 시작 |

알아둘 규칙
- `GRIP`은 잠금이 풀렸을 때만, `UNGRIP`은 잠겨 있어도 나갑니다 (`gesture_input.py:517-520`).
- 좌우와 상하는 동시에 안 됩니다. 더 많이 벗어난 축 하나만 갑니다 (`:244`).
- 이동을 시작하려면 손이 **한 번 정지 위치에 있어야** 합니다 (`teleop.py:63-66`).
- 같이 판정되면 좌우 → 상하 → 앞뒤 순으로 우선합니다 (`teleop.py:62`).

### 속도가 정해지는 곳

`실제 속도 = JOG_VEL[속도 단계] × SPEED_SCALE × stage_rate` (`main.drl:259`)

- 속도 단계: 손이 기준점에서 먼 정도. 0.34 미만 / 0.67 미만 / 그 이상 (`main.drl:203`)
- `SPEED_SCALE` = 0.6 (`main.drl:72`)
- `stage_rate` = 게임 단계별 0.7 / 0.85 / 1.0 (`game_ui.py:39` → `RATE` → `main.drl:399`)

| mm/s | 1단계 | 2단계 | 3단계 |
|---|---|---|---|
| 손 조금 | 25 | 31 | 36 |
| 손 중간 | 50 | 61 | 72 |
| 손 많이 | 76 | 92 | 108 |

숫자 1 / 2는 속도 비율이 0.5까지만 올라가므로 "손 중간"이 최고입니다.

## 3. 버튼 → 코드

| 버튼 / 키 | `game_ui.py` | 로봇으로 | Arduino로 |
|---|---|---|---|
| 서버 `연결` | :1385 → `ServerLink` :69 | `ROLE,UI,키` (서버까지만) | – |
| `Arduino 연결` | `_connect_conveyor` :911 | – | `PING` (0.4초마다) |
| `ZERO` | `_zero` :927 | – | `ZERO` |
| `게임 시작` / Enter | `start_game` :1019 | – (손 흔들기 대기) | – |
| (손 흔들기) | `_flow_tick` :1041 → `_begin_teleop` :1032 | `RATE,x`, `TELEOP,ON` | READY를 받으면 `START,n` |
| `성공` S / `실패` F | `submit_result` :1087 | `JOG,STOP`, `TELEOP,OFF` | OFF를 받으면 `RETURN` |
| `정지` / Esc | `stop_teleop` :1094 | `JOG,STOP`, `TELEOP,OFF` | `STOP` |
| `새 게임` | `reset_game` :1105 | – | – |

## 4. 한 턴의 진행 (`GamePanel.phase`)

```text
idle ─[게임 시작]→ ready ─[손 흔들기]→ starting_robot ─[TELEOP,READY]→ starting_belt
     ─[CONVEYOR START]→ play ─[성공/실패]→ stopping_robot ─[TELEOP,OFF]→ returning
     ─[HOME_DONE]→ 점수 확정 → 다음 사람 ready (3초 교대) 또는 finished
어디서든 문제 발생 → fault → ZERO를 다시 해야 idle
```

| 단계 | 제한 시간 | 넘어가는 코드 (`game_ui.py`) |
|---|---|---|
| `starting_robot` | 60초 | `handle_server_line` :988 |
| `starting_belt` | 3초 | `_on_conveyor_line` :948 |
| `play` | 없음 | `submit_result` :1087 |
| `stopping_robot` | 5초 | `handle_server_line` :995 |
| `returning` | 25초 | `_on_conveyor_line` :951 |

- 점수는 버튼을 누를 때가 아니라 **바구니가 HOME에 돌아온 뒤** 확정됩니다 (`game_state.py:37`).
- 단계는 플레이어마다 따로이고, **먼저 3번 성공**하면 승리합니다.

## 5. `main.drl` 읽는 순서

### 실행 흐름
`main` :430 → `home_at_start` :417 (HOME으로 이동) → 서버 접속 :433 → 반복 :439
→ 줄을 받음 `read_lines` :127 → `handle` :391 → 명령별 함수

반복문이 하는 안전 처리
- 0.3초 동안 수신이 없으면 정지 (:444-446)
- `TELEOP,OFF`가 섞여 오면 그 앞 명령은 버림 (:448)
- 밀린 `JOG`는 마지막 것만 실행 (:451-454)

### 함수

| 함수 | 줄 | 하는 일 |
|---|---|---|
| `start_teleop` | 366 | `TELEOP,ON` 처리. 시작 자세로 간 뒤 `TELEOP,READY` |
| `go_to_start` | 352 | 허용 상자 안이면 직선 이동, 밖이면 올라온 뒤 HOME을 거쳐 `START_POS` |
| `jog` | 211 | 방향·속도에 맞춰 `amovel`(비동기 직선 이동) 발행 |
| `reach_edge` / `measure_wrist` | 192 / 175 | 팔이 닿는 끝을 계산해 그 너머로 명령하지 않음 |
| `wait_motion` | 273 | 이동 중에도 `TELEOP,OFF`와 통신 끊김(0.6초)을 감시 |
| `arrived` | 287 | 목표에 못 갔으면 `TELEOP,BLOCKED` |
| `halt` / `force_stop` | 149 / 142 | `stop(DR_SSTOP)` |
| `close_gripper` / `open_gripper` | 311 / 321 | 툴 디지털 출력 1 / 2 |
| `pick` | 331 | 자동 집기 (지금은 꺼짐) |

### 자주 바꾸는 설정

| 설정 | 줄 | 지금 값 | 뜻 |
|---|---|---|---|
| `SERVER_IP` | 20 | 192.168.137.50 | **PC** IP |
| `ENABLE_MOTION_AFTER_VALIDATION` | 27 | True | False면 로봇이 안 움직임 |
| `FLOOR_Z` | 31 | 70 | 최소 높이 mm |
| `USE_LIMITS` | 35 | **False** | XYZ 이동 범위 제한 |
| `X/Y/Z_MIN, MAX` | 48-50 | – | 위가 True일 때의 범위. `Z_MIN` 250은 항상 "올라오는 높이"로 씀 |
| `TOOL_ANGLE` | 53 | 90 | 그리퍼 방향 |
| `HOME_J` / `START_POS` | 56 / 57 | (0,0,90,0,90,90) / (500,0,300) | 대기 자세 / 조종 시작 위치 |
| `DIRECTION` | 61 | 2장 표 | 방향이 반대면 부호를 바꿈 |
| `SPEED_SCALE` | 72 | 0.6 | 전체 속도 |
| `GRIPPER_SWITCH_WAIT` | 97 | 0.05 | 그리퍼가 안 움직이면 늘림 |

수정한 뒤에는 DART Studio에서 프로젝트를 **저장하지 말고** 닫았다가 다시 여세요. 저장하면 DART Studio에 남아 있던 옛 내용이 덮어쓸 수 있습니다.

## 6. 통신 규약

한 줄에 명령 하나, 줄바꿈으로 구분합니다.

| 방향 | 줄 | 의미 |
|---|---|---|
| 접속 | `ROLE,UI,키` / `ROLE,ROBOT,키` | 누구인지 알림. 키는 세 파일이 같아야 함 |
| GUI → 로봇 | `RATE,0.70` `TELEOP,ON` `TELEOP,OFF` `JOG,방향,0~1` `GRIP` `UNGRIP` | 서버가 형식 검사 (`robot_server.py:22`) |
| 로봇 → GUI | `TELEOP,MOVING/READY/OFF/BLOCKED,이유` `GRIPPER_ON/OFF` `LIMIT,방향` | 서버는 그대로 전달 (`:106`) |
| 서버 → GUI | `HELLO,OK` `ROBOT,CONNECTED/DISCONNECTED` `ERROR,...` | – |
| GUI → Arduino | `PING` `ZERO` `START,1~3` `RETURN` `STOP` | `Arduino.ino:58` |
| Arduino → GUI | `PONG` `ZERO_OK` `CONVEYOR START` `LEVEL,n` `RETURNING` `HOME_DONE` `STOPPING` `STOPPED` `ERROR,...` | `game_ui.py:939` |

### 컨베이어
- 속도 500 / 900 / 1300 STEP/s, 가속 500, 왕복 거리 3250 (`Arduino.ino:8-11`)
- `RETURN`은 바로 돌아오는 게 아니라, **가던 방향 끝까지 갔다가** HOME에서 멈춥니다 (`:71-77`, `:121-129`).
- `STOP`을 하면 위치 보정이 지워져 `ZERO`를 다시 해야 합니다 (`:29-30`).

## 7. 정지가 걸리는 경로

| 상황 | 어디서 멈추나 |
|---|---|
| 손이 사라짐 | `gesture_input.py:390` |
| 손 상태가 0.5초 이상 낡음 | `teleop.py:59` |
| Esc / 정지 | `game_ui.py:1094` |
| 카메라 끊김 | `game_ui.py:1061`, `:1072` |
| GUI가 꺼짐 | `robot_server.py:110-112` (로봇), Arduino 감시 |
| PC → 로봇 0.3초 끊김 | `main.drl:444` |
| 시작 자세 이동 중 0.6초 끊김 | `main.drl:281` |
| PC → Arduino 2초 끊김 | `Arduino.ino:117` |
| Arduino 응답 2.5초 없음 | `conveyor_controller.py:89` |

**이 코드의 정지는 비상정지가 아닙니다.** E-stop 담당자와 펜던트 Safety Zone이 필요합니다.

---

## 8. 리뷰 결과

### 시연 전에 꼭 알아야 하는 것

| # | 문제 | 위치 | 영향 | 지금 대처 |
|---|---|---|---|---|
| 1 | 성공/실패 뒤 **로봇은 그 자리에 있고** 벨트만 돌아옴 | `game_ui.py:995-998` | 바구니가 로봇/그리퍼와 부딪힐 수 있음 | 판정 전에 손을 올려 로봇을 바구니 위로 |
| 2 | 낮고 멀리 뻗은 채 끝나면 다음 시작의 "수직으로 올라오기"가 **닿지 않는 위치**가 됨 | `main.drl:358-360`, `:424-425` | `NOT REACHABLE`로 프로그램 종료 | 끝낼 때 팔을 몸 쪽으로 당기기 |
| 3 | XYZ 이동 제한이 꺼져 있음. 특이점·관절 한계 검사도 없음 | `main.drl:35` | 트레일러·로봇 몸체 쪽으로 갈 수 있음 | 펜던트 Safety Zone |
| 4 | 시작 자세로 갈 때 관절 이동이라 경로가 직선이 아님 | `main.drl:361`, `:427` | 바구니를 쓸 수 있음 | 이동 중 주변 비우기 |
| 5 | 로봇이 살아 있는지 GUI가 주기적으로 확인하지 않음 | `game_ui.py:1041-1046` | 조종 중 DRL이 멈춰도 연결이 남으면 벨트는 계속 감 | 로봇이 멈추면 Esc |
| 6 | 컨베이어 `STOP`은 감속 정지 (3단계는 약 2.5초). 리미트 스위치 없음 | `Arduino.ino:29-39` | 바로 안 멈춤 | 거리를 두기 |
| 7 | 정지한 뒤 바구니를 HOME으로 보내는 버튼이 없음 | `Arduino.ino:30`, `:72` | 손으로 옮기고 ZERO | – |

2번은 `main.drl`의 함수를 가짜 로봇 함수로 실행해 확인했습니다. TCP 미설정(플랜지 기준)으로 가정하면, 높이 70에서 앞으로 끝까지 뻗은 상태의 올라오기 목표가 799 mm로 팔 길이(약 779 mm)를 넘습니다.

### 알아두면 좋은 것

- 복귀 중에 카메라가 꺼지면 그 턴의 성공 점수가 사라집니다 (`game_ui.py:1072`).
- 2단계와 3단계는 편도 시간이 약 5.4초 / 5.1초로 거의 같습니다. 가속도 500이 작아 3단계는 최고 속도에 못 미칩니다.
- DART Studio 프로젝트 설정 파일(`DartStudio_Project.rcm`)의 대상 모델이 **M1013**입니다. 실제 로봇은 M0609이니 DART Studio에서 확인하세요. 영향은 확인하지 못했습니다.
- GUI의 Arduino 포트 기본값은 `COM4`인데 지금 Nano는 `COM3`입니다 (`game_ui.py:832`).

### 정리할 것

- `README.md`, `TEST_SCENARIO.md`가 옛 내용입니다 (`+1` / 다음 플레이어 방식, `turn_flow.py`, `dart_studio.py` 실행, Arduino 설명 없음). **지금 동작은 이 문서를 기준으로 보세요.**
- `requirements.txt`에 `pyserial`이 없어, 새 PC에서는 Arduino 연결이 실패합니다.
- `test_game_ui.py`는 옛 GUI 기준이라 13개 중 8개 실패, 2개 통과, 3개 건너뜀입니다.
- `Arduino.ino`를 `Arduino/` 폴더로 옮긴 것과 `game_ui.py` 수정이 커밋되지 않았습니다.
