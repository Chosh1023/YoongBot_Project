"""한 턴의 진행 상태 (Qt / 카메라 없이 동작하는 순수 로직)

  idle    대기. '게임 시작'을 누르기 전
  ready   참가자가 손을 흔들기를 기다리는 중
  play    조종 중. 사람이 '다음 플레이어'를 누를 때까지 계속한다 (제한 시간 없음)
"""


class TurnFlow:
    def __init__(self):
        self.reset()

    def reset(self):
        """새 턴"""
        self.phase = "idle"
        self._accept_from = 0.0

    def stop(self):
        """시작 신호 대기 / 조종을 중단한다"""
        self.reset()

    # ---------- 준비 ----------
    def wait_ready(self, now, delay=0.0):
        """손 흔들기를 기다린다. delay : 교대 직후 신호를 받지 않는 시간(초)"""
        self.phase = "ready"
        self._accept_from = now + delay

    def handover_left(self, now):
        return max(self._accept_from - now, 0.0) if self.phase == "ready" else 0.0

    def update_ready(self, wave_start):
        """wave_start : 흔들기를 시작한 시각 (없으면 None). 시작해도 되면 True.
        버튼을 누르기 전이나 교대 시간에 시작한 흔들기는 받지 않는다."""
        return self.phase == "ready" and wave_start is not None and wave_start >= self._accept_from

    # ---------- 조종 ----------
    def start_play(self):
        self.phase = "play"
