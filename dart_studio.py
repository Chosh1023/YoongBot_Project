# =========================================================
# YoogBot 텔레오퍼레이션 DRL  (DART Studio 에서 실행, Python 문법)
#
#   PC 의 robot_server.py 에 접속해서 손 제스처 명령을 받아 로봇팔을 움직인다.
#   수업 Quiz_5 의 dart_studio.py 와 같은 접속 방식 / 그리퍼 출력을 쓴다.
#
#   이동 범위 잠금 : 이동 명령의 목표점이 항상 '허용 범위의 경계' 이므로,
#   통신이 끊기거나 PC 가 멈춰도 로봇은 범위 밖으로 나가지 않는다.
#
#   주의 : 이 코드의 정지는 비상정지가 아니다. 비상정지 버튼과 두산 안전 설정
#          (Safety Zone / TCP 속도 제한) 을 함께 사용하고, 가상 모드에서 먼저 확인할 것.
# =========================================================

# ---------------------------------------------------------
# 접속 (robot_server.py 와 같은 값)
# ---------------------------------------------------------
SERVER_IP = "192.168.137.50"      # robot_server.py 를 실행하는 PC 의 IP
SERVER_PORT = 20000
ACCESS_KEY = "KW_QUIZ3_CHANGE_ME"

# ---------------------------------------------------------
# 반드시 실측 후 수정  ->  확인이 끝나면 True
# ---------------------------------------------------------
ENABLE_MOTION_AFTER_VALIDATION = False

# 허용 이동 범위 (DR_BASE 기준 TCP 위치, mm).  아래 숫자는 예시이므로 반드시 바꿀 것.
#   Z_MIN 은 트레일러 + 바구니 + 잡은 물체보다 충분히 높게 잡는다.
X_MIN, X_MAX = 450.0, 600.0
Y_MIN, Y_MAX = -150.0, 150.0
Z_MIN, Z_MAX = 250.0, 350.0

# 조종을 시작하는 자세 (허용 범위 안이어야 한다. 뒤의 3개는 그리퍼가 아래를 보는 방향)
HOME_J = posj(0, 0, 90, 0, 90, 0)
START_POS = posx(500.0, 0.0, 300.0, 0.0, 180.0, 0.0)

# 손 방향 -> 로봇 축 (0 = X, 1 = Y, 2 = Z) 과 부호.
#   조종자가 서는 위치에 따라 좌우가 반대가 될 수 있으니 낮은 속도에서 확인하고 부호를 바꾼다.
DIRECTION = {
    "RIGHT": (1, -1),
    "LEFT":  (1, 1),
    "UP":    (2, 1),
    "DOWN":  (2, -1),
}

# 전체 속도 배율 (0 보다 크고 1 이하). 실물 로봇의 첫 시험은 0.3 으로 낮춘다.
#   아래 JOG_VEL / MOVE_VEL / JOINT_VEL 에 곱해진다.
SPEED_SCALE = 0.6

# 조종 속도 3단계 [mm/s] 와 가속도 [mm/s^2].  트레일러 속도에 맞춰 천천히 올릴 것.
JOG_VEL = [60, 120, 180]
JOG_ACC = 200

# 조종 이외의 이동 (시작 자세 / 집기)
MOVE_VEL = 160
MOVE_ACC = 100
JOINT_VEL = 40
JOINT_ACC = 20

# ---------------------------------------------------------
# 자동 집기 : 고정된 자리의 물체를 GRIP 제스처 한 번으로 집어 START_POS 로 온다.
#   False 면 GRIP 은 지금 위치에서 그리퍼만 닫는다.
# ---------------------------------------------------------
USE_AUTO_PICK = False
PICK_POS = posx(500.0, 250.0, 120.0, 0.0, 180.0, 0.0)   # 실측해서 수정
PICK_SAFE_Z = 300.0                                     # 집으러 갈 때 지나는 높이

# ---------------------------------------------------------
# 그리퍼 (Quiz_5 : 툴 디지털 출력 1 = 닫기, 2 = 열기)
#   Quiz_5 예제의 wait(2) 는 놓는 타이밍이 2초 늦어지므로 아주 짧게 줄였다.
#   그리퍼가 동작하지 않으면 이 값을 조금씩 늘린다.
# ---------------------------------------------------------
GRIPPER_SWITCH_WAIT = 0.05

# 이 시간(초) 동안 PC 에서 아무것도 오지 않으면 정지 (PC 는 0.1초마다 보낸다)
WATCHDOG_S = 0.3
# 시작 위치 이동 / 자동 집기 중에 이 시간(초) 동안 아무것도 오지 않으면 정지
#   (수신 대기 횟수로 세므로 실제로는 조금 더 걸린다)
LINK_TIMEOUT_S = 0.6
ARRIVE_TOL = 5.0                  # 이동 후 목표와 이 이상 차이 나면 중단 [mm, deg]
EDGE_MARGIN = 1.0                 # 경계에서 이 거리 안이면 더 가지 않는다 [mm]


# ---------------------------------------------------------
# 상태
# ---------------------------------------------------------
sock = None
rx_buffer = ""
active = False          # 조종 중인지
holding = False         # 물체를 잡고 있는지
jog_direction = "STOP"  # 지금 실행 중인 이동 방향
jog_level = 0           # 지금 실행 중인 속도 단계
limit_reported = ""


def send_msg(msg):
    client_socket_write(sock, (msg + "\n").encode())


def read_lines(timeout):
    # 받은 줄 목록. 시간 초과면 [], 연결이 끊기면 None.
    # 한 번의 수신에 여러 줄이 붙어 오거나 잘려 올 수 있어 줄바꿈으로 나눈다.
    global rx_buffer
    res, rx_data = client_socket_read(sock, -1, timeout)
    if res == -3:
        return []
    if res <= 0:
        return None
    rx_buffer = rx_buffer + rx_data.decode()
    parts = rx_buffer.split("\n")
    rx_buffer = parts.pop()
    return [p.strip() for p in parts if p.strip()]


def force_stop():
    global jog_direction, jog_level
    stop(DR_SSTOP)
    jog_direction = "STOP"
    jog_level = 0


def halt():
    if jog_direction != "STOP":
        force_stop()


def limits():
    return [(X_MIN, X_MAX), (Y_MIN, Y_MAX), (Z_MIN, Z_MAX)]


def config_error():
    # 설정값 확인
    if not 0 < SPEED_SCALE <= 1:
        return "SPEED_SCALE"
    if USE_AUTO_PICK and PICK_SAFE_Z < Z_MIN:
        return "PICK_SAFE_Z_BELOW_Z_MIN"
    for i in range(3):
        low, high = limits()[i]
        if low >= high:
            return "LIMIT_MIN_MAX"
        if not low <= START_POS[i] <= high:
            return "START_OUTSIDE_LIMITS"
    return ""


def speed_level(speed):
    if speed < 0.34:
        return 1
    if speed < 0.67:
        return 2
    return 3


def jog(direction, speed):
    # 방향이나 속도 단계가 바뀔 때만 새 이동 명령을 낸다
    global jog_direction, jog_level, limit_reported
    if direction not in DIRECTION:
        halt()
        limit_reported = ""
        return
    level = speed_level(speed)
    if direction == jog_direction and level == jog_level:
        return
    if direction != jog_direction:
        halt()

    axis, sign = DIRECTION[direction]
    low, high = limits()[axis]
    cur, sol = get_current_posx()
    edge = high if sign > 0 else low
    if (edge - cur[axis]) * sign <= EDGE_MARGIN:          # 이미 경계 (또는 그 밖)
        halt()
        if limit_reported != direction:
            limit_reported = direction
            send_msg("LIMIT," + direction)
        return

    target = [min(max(cur[i], limits()[i][0]), limits()[i][1]) for i in range(3)]
    target[axis] = edge                                   # 목표는 항상 범위 안
    amovel(posx(target[0], target[1], target[2], START_POS[3], START_POS[4], START_POS[5]),
           vel=JOG_VEL[level - 1] * SPEED_SCALE, acc=JOG_ACC, ref=DR_BASE, ra=DR_MV_RA_OVERRIDE)
    jog_direction = direction
    jog_level = level
    limit_reported = ""


def abort_move(reply):
    global active
    force_stop()
    active = False
    send_msg(reply)


def wait_motion():
    # 비동기 이동이 끝날 때까지 기다리면서 정지 요청과 통신 끊김을 확인한다.
    # 이동 중에 들어온 조종 / 그리퍼 명령은 오래된 것이므로 버린다.
    wait(0.1)
    silent = 0.0
    while check_motion() != 0:
        lines = read_lines(0.05)
        silent = 0.0 if lines else silent + 0.05
        if lines is None or "TELEOP,OFF" in lines or silent >= LINK_TIMEOUT_S:
            abort_move("TELEOP,OFF")
            return False
    return True


def arrived(current, target, count):
    # 컨트롤러가 이동을 거부했거나 중간에 멈췄는데 다음 동작으로 넘어가지 않도록 확인
    if all(abs(current[i] - target[i]) <= ARRIVE_TOL for i in range(count)):
        return True
    tp_log("NOT AT TARGET: " + str(current))
    abort_move("TELEOP,BLOCKED,NOT_AT_TARGET")
    return False


def move_line(target):
    amovel(target, vel=MOVE_VEL * SPEED_SCALE, acc=MOVE_ACC, ref=DR_BASE)
    if not wait_motion():
        return False
    cur, sol = get_current_posx()
    return arrived(cur, target, 3)


def move_joint(target):
    amovej(target, vel=JOINT_VEL * SPEED_SCALE, acc=JOINT_ACC)
    if not wait_motion():
        return False
    return arrived(get_current_posj(), target, 6)


def close_gripper():
    global holding
    set_tool_digital_output(-1)
    set_tool_digital_output(-2)
    wait(GRIPPER_SWITCH_WAIT)
    set_tool_digital_output(1)
    holding = True
    send_msg("GRIPPER_ON")


def open_gripper():
    global holding
    set_tool_digital_output(-1)
    set_tool_digital_output(-2)
    wait(GRIPPER_SWITCH_WAIT)
    set_tool_digital_output(2)
    holding = False
    send_msg("GRIPPER_OFF")


def pick():
    above = posx(PICK_POS[0], PICK_POS[1], PICK_SAFE_Z, PICK_POS[3], PICK_POS[4], PICK_POS[5])
    send_msg("TELEOP,PICKING")
    if not move_line(above):
        return
    open_gripper()
    if not move_line(PICK_POS):
        return
    close_gripper()
    wait(0.5)
    if not move_line(above):
        return
    if not move_line(START_POS):
        return
    send_msg("TELEOP,READY")


def go_to_start():
    # 이미 허용 범위 안이면 START_POS 로 직선 이동한다 (범위가 상자 모양이라 밖으로 나가지 않는다).
    # 밖이면 낮은 곳에서는 먼저 수직으로 올라온 뒤 HOME 을 거쳐 간다.
    cur, sol = get_current_posx()
    inside = all(limits()[i][0] - EDGE_MARGIN <= cur[i] <= limits()[i][1] + EDGE_MARGIN for i in range(3))
    if not inside:
        if cur[2] < Z_MIN:
            if not move_line(posx(cur[0], cur[1], Z_MIN, cur[3], cur[4], cur[5])):
                return False
        if not move_joint(HOME_J):
            return False
    return move_line(START_POS)


def start_teleop():
    global active, limit_reported
    error = config_error()
    if not ENABLE_MOTION_AFTER_VALIDATION:
        error = "ENABLE_MOTION_AFTER_VALIDATION_IS_FALSE"
    if error:
        tp_log("BLOCKED: " + error)
        send_msg("TELEOP,BLOCKED," + error)
        return
    halt()
    active = True
    limit_reported = ""
    send_msg("TELEOP,MOVING")
    if not go_to_start():
        return
    cur, sol = get_current_posx()
    tp_log("READY " + str(cur))
    send_msg("TELEOP,READY")


def stop_teleop():
    abort_move("TELEOP,OFF")


def handle(line):
    parts = line.split(",")
    command = parts[0]
    if line == "TELEOP,ON":
        start_teleop()
    elif line == "TELEOP,OFF":
        stop_teleop()
    elif not active:
        return
    elif command == "GRIP":
        if not holding:
            halt()
            if USE_AUTO_PICK:
                pick()
            else:
                close_gripper()
    elif command == "UNGRIP":
        open_gripper()                  # 이동 중에도 바로 놓는다
    elif command == "JOG" and len(parts) == 3:
        jog(parts[1], float(parts[2]))


def main():
    global sock
    sock = client_socket_open(SERVER_IP, SERVER_PORT)
    send_msg("ROLE,ROBOT," + ACCESS_KEY)
    tp_log("TELEOP WAIT  ENABLE=" + str(ENABLE_MOTION_AFTER_VALIDATION) + "  SPEED_SCALE=" + str(SPEED_SCALE))
    tp_log("LIMIT XYZ " + str(limits()))
    try:
        while True:
            lines = read_lines(WATCHDOG_S)
            if lines is None:
                tp_log("SOCKET DISCONNECTED")
                break
            if not lines:
                halt()                  # 감시 시간 초과 : 정지
                continue
            # 정지 요청이 섞여 오면 그 앞의 명령은 모두 버린다
            while "TELEOP,OFF" in lines[1:]:
                lines = lines[lines.index("TELEOP,OFF", 1):]
            # 밀린 JOG 는 마지막 것만 실행하고, 나머지 명령은 순서대로 처리
            jogs = [i for i, text in enumerate(lines) if text.startswith("JOG,")]
            for i, text in enumerate(lines):
                if i in jogs and i != jogs[-1]:
                    continue
                handle(text)
    finally:
        force_stop()
        client_socket_close(sock)
        tp_log("PROGRAM END")


main()
