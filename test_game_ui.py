"""game_ui.py 테스트 :  pip install pytest PyQt6 opencv-python mediapipe pillow (+ pymodbus==3.13.1)  ->  python -m pytest test_game_ui.py -v

- GameState 순수 로직
- 관리자 모드 / 점수 / 턴 (서버 없이)
- 팀 gesture_input.py 연동 (카메라 / 모델만 가짜, 판정 / 잠금 / 이벤트 / 화면 그리기는 실제 코드)
- 실제 server.py Hub 에 접속 (가짜 로봇 포함) : 규약 호환 확인 (server.py 가 없으면 생략)
- client.py MainWindow 에 탭으로 넣었을 때 동작 확인
"""
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PyQt6.QtWidgets import QApplication

import game_ui
from game_ui import GamePanel, GameState, GameWindow, ServerLink

HERE = Path(__file__).resolve().parent
APP = game_ui.make_app(["test"])


game_ui.CAMERA_AUTOSTART = False    # 테스트에서는 실제 카메라를 자동으로 열지 않는다


def pump(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        APP.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


# ---------------------------------------------------------- 순수 로직
def test_turn_order_is_A1_B1_A2_B2_A3_B3():
    g = GameState()
    order = []
    while not g.finished:
        order.append((g.player, g.stage))
        g.next_turn()
    assert order == [("A", 1), ("B", 1), ("A", 2), ("B", 2), ("A", 3), ("B", 3)]


def test_points_go_to_current_player_and_stage_and_never_below_zero():
    g = GameState()
    assert not g.add_point(-1)
    g.add_point(); g.add_point()
    g.next_turn(); g.add_point()
    g.next_turn(); g.add_point(); g.add_point(-1); g.add_point()
    assert g.scores == {"A": [2, 1, 0], "B": [1, 0, 0]}
    assert g.total("A") == 3 and g.winners() == ["A"]


def test_finish_prev_jump_and_tie():
    g = GameState()
    for _ in range(6):
        g.next_turn()
    assert g.finished and not g.add_point() and not g.next_turn()
    assert g.prev_turn() and not g.finished and (g.player, g.stage) == ("B", 3)
    assert g.set_turn(2) and (g.player, g.stage) == ("A", 2)
    assert not g.set_turn(6)
    assert g.result_text().startswith("무승부")


# ---------------------------------------------------------- 패널 (서버 없음)
def test_panel_admin_mode_controls(tmp_path, monkeypatch):
    monkeypatch.setattr(game_ui, "RESULT_CSV", tmp_path / "r.csv")
    p = GamePanel()
    p.show()
    assert p.admin_box.isHidden() and not p.strip.buttons[0].isEnabled()
    p.set_admin(True)
    assert not p.admin_box.isHidden() and p.strip.buttons[3].isEnabled()
    assert not p.btn_minus.isEnabled()
    p.btn_plus.click(); p.btn_plus.click()
    assert p.game.scores["A"][0] == 2 and p.board.cells["A", 4].text() == "2"
    p.btn_next.click()
    assert "1단계" in p.banner.text() and "플레이어 B" in p.banner.text()
    p.strip.buttons[4].click()                          # 3단계 A 로 바로 지정
    assert (p.game.player, p.game.stage) == ("A", 3)
    p.btn_plus.click()
    p.strip.buttons[5].click()
    assert p.btn_next.text().startswith("게임 종료")
    p.btn_next.click()
    assert p.game.finished and "A 승리 (3 : 0)" in p.banner.text()
    assert "A 승리" in (tmp_path / "r.csv").read_text(encoding="utf-8-sig")
    assert not p.btn_robot.isEnabled()                  # ROBOT_COMMAND 미설정 / 서버 없음
    p.reset_game(confirm=False)
    assert p.game.turn == 0 and p.game.total("A") == 0


def test_spectator_window_follows_panel():
    p = GamePanel()
    p.open_spectator()
    p.set_admin(True)
    p.add_point(1); p.next_turn()
    assert p.spectator.banner.text() == p.banner.text()
    assert p.spectator.board.cells["A", 1].text() == "1"
    p.spectator.close()


# ---------------------------------------------------------- 카메라 (손 모션 플레이어 화면)
def test_camera_feed_on_panel_and_spectator():
    pytest.importorskip("cv2")
    p = GamePanel()
    p.show()
    p.open_spectator()
    p.camera.start("test")                              # 실제 웹캠 대신 테스트 영상
    assert pump(lambda: p.camera.running and p.camera.view.image is not None
                and p.spectator.video.image is not None)
    assert p.camera.view.image.width() == 640
    assert not p.camera.source.isEnabled() and p.camera.btn_toggle.text() == "카메라 끄기"
    assert p.camera.view.overlay == "1단계 · 플레이어 A"
    p.set_admin(True)
    p.next_turn()
    assert p.spectator.video.overlay == "1단계 · 플레이어 B"
    p.camera.chk_mirror.setChecked(False)
    assert p.camera.worker.mirror is False
    p.camera.start("test")                              # 다시 켜도 이전 스레드 상태가 섞이지 않는다
    assert pump(lambda: p.camera.running and "동작 중" in p.camera.status_text, 3)
    p.camera.toggle()
    assert p.camera.worker is None and p.camera.view.image is None
    assert pump(lambda: p.spectator.video.image is None)
    assert p.camera.btn_toggle.text() == "카메라 켜기" and p.camera.source.isEnabled()
    p.shutdown()


def test_camera_open_failure_is_reported(tmp_path):
    pytest.importorskip("cv2")
    p = GamePanel()
    p.camera.start(str(tmp_path / "no_such_video.mp4"))
    assert pump(lambda: p.camera.worker is None)
    assert "열기 실패" in p.camera.status_text and not p.camera.running
    assert "열기 실패" in p.camera.view.placeholder
    p.shutdown()


# ---------------------------------------------------------- 팀 손 인식 모듈 (gesture_input.py)
GESTURE_DIR = Path(os.environ.get(
    "GESTURE_DIR", HERE.parent / "YoongBot_Project" / "YoongBot_Project-main"))
if (GESTURE_DIR / "gesture_input.py").exists():
    sys.path.insert(0, str(GESTURE_DIR))


def _hand(cx, cy, fist):
    """MediaPipe 손 랜드마크 21개 흉내 (손목 아래, 손가락 위쪽). fist 면 손끝이 둘째마디보다 손목에 가깝다"""
    from types import SimpleNamespace as P
    pts = [P(x=cx, y=cy, z=0.0) for _ in range(21)]
    pts[0] = P(x=cx, y=cy + 0.12, z=0.0)                                    # 손목
    for i, fx in zip((5, 9, 13, 17), (-0.045, -0.015, 0.015, 0.045)):      # MCP
        pts[i] = P(x=cx + fx, y=cy, z=0.0)
    for (tip, pip), fx in zip(((8, 6), (12, 10), (16, 14), (20, 18)), (-0.045, -0.015, 0.015, 0.045)):
        pts[pip] = P(x=cx + fx, y=cy - 0.05, z=0.0)
        pts[pip - 1] = P(x=cx + fx, y=cy - 0.03, z=0.0)
        pts[tip - 1] = P(x=cx + fx, y=cy - (0.02 if fist else 0.08), z=0.0)
        pts[tip] = P(x=cx + fx, y=cy + (0.02 if fist else -0.11), z=0.0)
    for i, (dx, dy) in zip((1, 2, 3, 4), ((-0.04, 0.09), (-0.06, 0.06), (-0.075, 0.03), (-0.085, 0.0))):
        pts[i] = P(x=cx + dx, y=cy + dy, z=0.0)
    return pts


class ScriptedLandmarker:
    """보자기로 1.4초 가만히 (잠금 해제) -> 오른쪽으로 이동 -> 주먹 (GRIP)"""

    def __init__(self):
        self.t0 = None

    def detect_for_video(self, _image, ts_ms):
        from types import SimpleNamespace as P
        t = ts_ms / 1000.0
        self.t0 = self.t0 if self.t0 is not None else t
        e = t - self.t0
        if e < 1.4:
            lm = _hand(0.5, 0.55, False)
        elif e < 3.0:
            lm = _hand(0.68, 0.55, False)
        else:
            lm = _hand(0.68, 0.55, True)
        return P(hand_landmarks=[lm], hand_world_landmarks=[lm])

    def close(self):
        pass


class FakeCam:
    def __init__(self, *a, **k):
        import numpy as np
        self.np = np

    def isOpened(self):
        return True

    def read(self):
        time.sleep(1 / 30)
        img = self.np.full((480, 640, 3), 70, self.np.uint8)
        return True, img

    def release(self):
        pass


@pytest.fixture
def gm(monkeypatch):
    """실제 gesture_input 모듈 (카메라 / MediaPipe 모델만 가짜로 바꿈 : 판정 / 잠금 / 이벤트 / 화면 그리기는 진짜)"""
    gm = pytest.importorskip("gesture_input")
    real_tracker = gm.GestureTracker
    monkeypatch.setattr(gm, "open_camera", lambda *a, **k: FakeCam())
    monkeypatch.setattr(gm, "GestureTracker", lambda *a, **k: real_tracker(landmarker=ScriptedLandmarker()))
    return gm


def gesture_text_ok(p):
    return pump(lambda: "오른쪽" in p.camera.lbl_gesture.text() or "주먹" in p.camera.lbl_gesture.text(), 3)


def test_gesture_source_shows_team_recognition_and_keeps_robot_events(gm):
    p = GamePanel()
    p.show()
    p.open_spectator()
    moves = []
    p.camera.gesture_changed.connect(lambda st: moves.append((st.armed, st.move)))
    p.camera.start("gesture")
    assert pump(lambda: p.camera.running and p.camera.view.image is not None, 8)
    assert p.spectator.video.image is not None
    assert not p.camera.chk_mirror.isEnabled() and not p.camera.lbl_gesture.isHidden()
    gi = p.camera.gesture
    assert isinstance(gi, gm.GestureInput) and gi.running and gi.show_window is False
    assert pump(lambda: (True, "RIGHT") in moves, 8)     # 잠금 해제 후 오른쪽 이동
    assert moves.index((True, "RIGHT")) > moves.index((False, "STOP"))
    assert gesture_text_ok(p)
    assert pump(lambda: "손 제스처 GRIP (집기) - 플레이어 A" in p.log_view.toPlainText(), 8)
    assert gi.get_event() == "GRIP"                    # 로봇 제어 코드가 읽는 큐는 그대로 남아 있다
    assert "주먹" in p.camera.lbl_gesture.text()
    p.camera.stop()
    assert not gi.running and p.camera.gesture is None and p.camera.lbl_gesture.isHidden()
    p.shutdown()


def test_attach_gesture_from_robot_code_does_not_stop_it(gm):
    seen = []
    gi = gm.GestureInput(camera_index=0, show_window=False, on_event=lambda ev, st: seen.append(ev))
    gi.start()                                          # 로봇 제어 코드가 켠 것
    p = GamePanel()
    p.camera.attach_gesture(gi)
    assert pump(lambda: p.camera.view.image is not None, 8)
    assert p.camera.gesture is gi
    assert pump(lambda: "손 제스처 GRIP" in p.log_view.toPlainText(), 8)
    assert seen == ["GRIP"]                             # 로봇 코드의 콜백도 그대로 불린다
    p.camera.stop()
    assert gi.running                                   # UI 는 끄지 않는다
    assert gi.on_event is not None and gi.on_event.__name__ == "<lambda>"   # 원래 콜백으로 복원
    gi.stop()
    p.shutdown()


def test_gesture_source_without_module_reports_clearly(monkeypatch):
    monkeypatch.setitem(sys.modules, "gesture_input", None)
    p = GamePanel()
    p.camera.start("gesture")
    assert pump(lambda: p.camera.worker is None, 5)
    assert "gesture_input.py" in p.camera.status_text and not p.camera.running
    p.shutdown()


# ---------------------------------------------------------- 실제 server.py
HARNESS = r"""
import asyncio, sys
sys.path.insert(0, sys.argv[1])
import server
async def main():
    hub = server.Hub()
    srv = await asyncio.start_server(hub.handle, "127.0.0.1", 0)
    print("PORT", srv.sockets[0].getsockname()[1], flush=True)
    async with srv:
        await srv.serve_forever()
asyncio.run(main())
"""


@pytest.fixture
def server_port():
    """server.py 의 Hub 를 그대로 사용 (Modbus 502 는 띄우지 않음 : 게임 UI 와 무관)"""
    if not (HERE / "server.py").exists():
        pytest.skip("server.py 가 같은 폴더에 없음 (서버 연동 테스트 생략)")
    proc = subprocess.Popen([sys.executable, "-c", HARNESS, str(HERE)],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    line = proc.stdout.readline()
    assert line.startswith("PORT"), "server harness failed"
    yield int(line.split()[1])
    proc.kill()
    proc.wait()


class FakeRobot:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.s.sendall(f"ROLE,ROBOT,{game_ui.ACCESS_KEY}\n".encode())
        self.buf = b""

    def read_line(self, timeout=5.0):
        self.s.settimeout(0.02)
        end = time.monotonic() + timeout
        while b"\n" not in self.buf and time.monotonic() < end:
            APP.processEvents()
            try:
                self.buf += self.s.recv(1024)
            except socket.timeout:
                pass
        line, _, self.buf = self.buf.partition(b"\n")
        return line.decode()

    def send(self, line):
        self.s.sendall((line + "\n").encode())

    def close(self):
        self.s.close()


def test_standalone_window_talks_to_real_server(server_port, monkeypatch):
    monkeypatch.setattr(game_ui, "ROBOT_COMMAND", "START,5A")
    robot = FakeRobot(server_port)
    win = GameWindow()
    win.link.open("127.0.0.1", server_port)
    p = win.panel
    assert pump(lambda: p.server_ok and p.robot_ok)
    assert "서버 연결" in p.lbl_server.text() and "로봇 연결" in p.lbl_robot.text()

    p.set_admin(True)
    assert p.btn_robot.isEnabled()
    p.btn_robot.click()
    assert robot.read_line() == "start5A"               # server.py 가 DRL 로 보내는 명령
    assert pump(lambda: p.robot_text == "동작 중") and not p.btn_robot.isEnabled()
    robot.send("TASK5_DONE,A")
    assert pump(lambda: p.robot_text == "대기" and p.btn_robot.isEnabled())
    assert "로봇 동작 완료" in p.log_view.toPlainText()

    robot.close()
    assert pump(lambda: not p.robot_ok) and not p.btn_robot.isEnabled()
    win.close()


def test_second_ui_is_rejected_with_clear_message(server_port):
    first = ServerLink()
    first.open("127.0.0.1", server_port)
    assert pump(lambda: first.ready)
    msgs = []
    second = ServerLink()
    second.link_changed.connect(lambda ok, t: msgs.append((ok, t)))
    second.open("127.0.0.1", server_port)
    assert pump(lambda: msgs)
    assert msgs[0][0] is False and "client.py" in msgs[0][1]
    first.close(); second.close()


def test_embedded_in_client_py(server_port, monkeypatch):
    """INTEGRATION 의 3줄을 client.py MainWindow 에 적용한 것과 같은 상태로 확인"""
    client = pytest.importorskip("client")
    monkeypatch.setattr(game_ui, "ROBOT_COMMAND", "START,5B")
    monkeypatch.setattr(client, "DEFAULT_SOCKET_PORT", server_port)
    robot = FakeRobot(server_port)
    w = client.MainWindow()

    # --- client.py 에 붙일 코드와 동일 ---
    w.game = GamePanel(send=lambda line: w.socket_ready_flag and
                       w.socket.write((line + "\n").encode("utf-8")) > 0)
    w.tabs.addTab(w.game, "게임")
    original = w.on_message

    def on_message(line):
        original(line)
        w.game.handle_server_line(line)
    w.on_message = on_message
    # -------------------------------------

    w.ip.setText("127.0.0.1")
    w.connect_server()
    g = w.game
    assert pump(lambda: g.server_ok and g.robot_ok and w.robot_ready)
    g.set_admin(True)
    g.btn_robot.click()
    assert robot.read_line() == "start5B"
    assert pump(lambda: w.busy)                         # client.py 도 같은 상태를 본다
    robot.send("TASK5_DONE,B")
    assert pump(lambda: not w.busy and g.robot_text == "대기")
    assert w.work_state_text == "Task5B 완료"
    robot.close()
    w.game.shutdown()                                   # closeEvent 에 넣는 4번째 줄
    w.close()
