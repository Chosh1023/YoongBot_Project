"""손 제스처 상태 -> 로봇 서버 명령 (Qt / 카메라 없이 동작하는 순수 로직)

  start() 후 PERIOD_S 마다 tick() 을 부르면 이동 명령(JOG)과 GRIP / UNGRIP 을 보낸다.
  JOG 는 정지일 때도 계속 보낸다. 로봇은 이것이 끊기면 스스로 멈춘다.
"""
import time

PERIOD_S = 0.1              # tick() 주기 (dart_studio.py 의 WATCHDOG_S 보다 짧아야 한다)
STALE_S = 0.5               # 제스처 상태가 이보다 오래되면 정지


class Teleop:
    def __init__(self, send):
        """send : 서버로 한 줄을 보내는 함수 (성공하면 True)"""
        self.send = send
        self.active = False         # 조종 모드 요청 중
        self.ready = False          # 로봇이 조종 명령을 받을 수 있는 상태
        self.need_neutral = True    # 손이 정지 위치로 돌아와야 이동 명령을 보낸다
        self.last_direction = "STOP"

    def start(self, gi, rate=1.0):
        """rate : 이번 판의 조종 속도 비율 0.1~1.0 (라운드별 차등)"""
        gi.clear_events()           # 조종 전에 쌓인 GRIP / UNGRIP 은 버린다
        gi.lock()                   # 손을 다시 1초 가만히 둬야 움직인다
        if not (self.send(f"RATE,{rate:.2f}") and self.send("TELEOP,ON")):
            return False
        self.active, self.ready, self.need_neutral = True, False, True
        return True

    def stop(self):
        if not self.active:
            return
        self.send("JOG,STOP,0.00")
        self.send("TELEOP,OFF")
        self.active = self.ready = False
        self.last_direction = "STOP"

    def on_robot_line(self, line):
        """로봇이 보낸 TELEOP,... 줄을 반영한다"""
        parts = line.strip().split(",")
        if parts[0] != "TELEOP" or len(parts) < 2:
            return
        if parts[1] == "READY":
            self.ready, self.need_neutral = True, True
        elif parts[1] in ("MOVING", "PICKING"):
            self.ready = False
        elif parts[1] in ("OFF", "BLOCKED"):
            self.active = self.ready = False

    def tick(self, gi, now=None):
        if not self.active:
            return
        now = time.monotonic() if now is None else now
        events = []
        while (event := gi.get_event()) is not None:
            events.append(event)            # 로봇이 준비 안 된 동안의 이벤트는 버려진다
        state = gi.get_state()
        direction, speed = "STOP", 0.0
        if self.ready and now - state.timestamp <= STALE_S:
            for event in events:
                self.send(event)
            wanted = next((d for d in (state.move, state.lift, state.depth) if d != "STOP"), "STOP")
            if wanted == "STOP":
                self.need_neutral = False
            elif not self.need_neutral:
                direction, speed = wanted, state.speed
        self.last_direction = direction
        self.send(f"JOG,{direction},{speed:.2f}")
