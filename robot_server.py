"""게임 UI 와 두산 로봇(DART Studio) 사이를 이어 주는 TCP 중계 서버.

  실행 :  python robot_server.py
  접속 규약은 수업 Quiz_5 의 server.py 와 같다 (ROLE,UI,<키> / ROLE,ROBOT,<키>, 줄바꿈 구분).
  UI 가 보낼 수 있는 명령 : PING, TELEOP,ON, TELEOP,OFF, GRIP, UNGRIP, JOG,<방향>,<속도 0~1>,
                            RATE,<속도 비율 0.1~1>
  로봇이 보낸 줄은 그대로 UI 로 전달한다.

  Quiz_5 server.py 와 같은 포트(20000)를 쓰므로 동시에 실행하지 않는다.
  격리된 실습 네트워크에서만 사용할 것.
"""
import asyncio
import logging

BIND_IP = "0.0.0.0"
SOCKET_PORT = 20000
ACCESS_KEY = "KW_QUIZ3_CHANGE_ME"       # game_ui.py / dart_studio.py 와 같은 값
DIRECTIONS = ("STOP", "LEFT", "RIGHT", "UP", "DOWN", "FORWARD", "BACKWARD")
LOG = logging.getLogger("yoongbot.server")


def valid_command(line):
    """UI 명령 검사 : 로봇으로 넘겨도 되는 형식인지"""
    if line in ("TELEOP,ON", "TELEOP,OFF", "GRIP", "UNGRIP"):
        return True
    parts = line.split(",")
    if len(parts) == 2 and parts[0] == "RATE":
        try:
            return 0.1 <= float(parts[1]) <= 1.0
        except ValueError:
            return False
    if len(parts) != 3 or parts[0] != "JOG" or parts[1] not in DIRECTIONS:
        return False
    try:
        return 0.0 <= float(parts[2]) <= 1.0
    except ValueError:
        return False


class Hub:
    def __init__(self):
        self.robot = None
        self.ui = None          # 조종하는 UI 는 한 개만

    @staticmethod
    async def send(writer, line):
        if writer is None or writer.is_closing():
            return
        try:
            writer.write((line + "\n").encode("utf-8"))
            await writer.drain()
        except (ConnectionError, OSError):
            LOG.warning("send failed: %s", line)

    async def on_ui(self, line):
        if line == "PING":
            await self.send(self.ui, "PONG")
        elif not valid_command(line):
            await self.send(self.ui, "ERROR,UNKNOWN_UI_COMMAND")
        elif self.robot is None or self.robot.is_closing():
            if not line.startswith("JOG,"):
                await self.send(self.ui, "ERROR,ROBOT_NOT_CONNECTED")
        else:
            await self.send(self.robot, line)

    async def handle(self, reader, writer):
        role = None
        try:
            hello = await asyncio.wait_for(reader.readline(), timeout=10)
            fields = hello.decode("utf-8", errors="replace").strip().split(",")
            if len(fields) != 3 or fields[0] != "ROLE" or fields[2] != ACCESS_KEY:
                await self.send(writer, "ERROR,AUTH")
                return
            if fields[1] == "ROBOT":
                # 비상정지 뒤에는 이전 접속이 안 끊긴 채 남을 수 있어 새 접속으로 바꾼다.
                # UI 에는 먼저 DISCONNECTED 를 보내 진행 중이던 조종을 끝내게 한다.
                old, role, self.robot = self.robot, "ROBOT", writer
                if old is not None and not old.is_closing():
                    LOG.warning("robot reconnected: closing the old connection")
                    old.close()
                    await self.send(self.ui, "ROBOT,DISCONNECTED")
                await self.send(self.ui, "ROBOT,CONNECTED")
            elif fields[1] == "UI":
                if self.ui is not None and not self.ui.is_closing():
                    await self.send(writer, "ERROR,UI_ALREADY_CONNECTED")
                    return
                role, self.ui = "UI", writer
                await self.send(writer, "HELLO,OK")
                await self.send(writer, "ROBOT,CONNECTED" if self.robot else "ROBOT,DISCONNECTED")
            else:
                await self.send(writer, "ERROR,UNKNOWN_ROLE")
                return
            LOG.info("%s connected: %s", role, writer.get_extra_info("peername"))

            while True:
                raw = await reader.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if role == "UI":
                    await self.on_ui(line)
                else:
                    LOG.info("robot: %s", line)
                    await self.send(self.ui, line)
        except (ConnectionError, OSError, asyncio.TimeoutError, ValueError) as exc:
            LOG.warning("%s session ended: %s", role, exc)
        finally:
            if role == "UI" and self.ui is writer:
                self.ui = None
                await self.send(self.robot, "TELEOP,OFF")       # 조종자가 사라지면 정지
            elif role == "ROBOT" and self.robot is writer:
                self.robot = None
                await self.send(self.ui, "ROBOT,DISCONNECTED")
            if role:
                LOG.info("%s disconnected", role)
            writer.close()


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    server = await asyncio.start_server(Hub().handle, BIND_IP, SOCKET_PORT)
    LOG.info("robot server: %s:%d", BIND_IP, SOCKET_PORT)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Server stopped")
