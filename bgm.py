"""게임 배경음악 / 효과음

음악 파일은 저작권 걱정이 없도록 numpy 로 직접 합성해 sounds/ 폴더에 WAV 로 저장한다.
(처음 실행할 때 한 번 만들고, 다음부터는 저장된 파일을 쓴다. 지우면 다시 만든다)

  bgm_stage1~3.wav  조종 중 반복되는 긴장감 있는 음악 (단계가 오를수록 빨라진다)
  start.wav         조종을 시작할 때 '쿵' 하는 효과음
  finish.wav        게임이 끝났을 때 팡파르
  bgm_lobby.wav     시작 / 입장 화면의 밝은 음악
  beep / beep_high / shutter / join   사진 촬영 카운트다운, 찰칵, 입장 효과음
  timeover.wav      제한 시간이 끝났을 때 부저

직접 고른 음악을 쓰려면 CUSTOM_BGM 에 WAV 파일 경로를 넣는다.
"""
import math
import wave
from pathlib import Path

import numpy as np

SOUND_DIR = Path(__file__).with_name("sounds")
CUSTOM_BGM = ""                 # 예: "sounds/my_bgm.wav" (WAV 만 가능). 비워 두면 합성 음악
BGM_VOLUME = 0.35               # 0.0 ~ 1.0
SFX_VOLUME = 0.6
STAGE_BPM = (124, 138, 152)     # 1 / 2 / 3단계 빠르기
RATE = 22050                    # 샘플링 주파수 (작게 해서 파일 크기를 줄인다)
SYNTH_VERSION = 2              # 소리를 바꾸면 올린다 (예전 파일을 다시 만든다)


# ---------------------------------------------------------------------------
# 합성
# ---------------------------------------------------------------------------
def _freq(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _tone(freq, dur, kind="saw", decay=6.0, attack=0.004):
    t = np.arange(int(dur * RATE)) / RATE
    if kind == "saw":           # 배음 몇 개만 더한 톱니파 (거칠지 않게)
        y = sum(np.sin(2 * np.pi * freq * k * t) / k for k in range(1, 7))
    elif kind == "square":
        y = sum(np.sin(2 * np.pi * freq * k * t) / k for k in range(1, 9, 2))
    else:
        y = np.sin(2 * np.pi * freq * t)
    env = np.exp(-decay * t) * np.minimum(t / attack, 1.0)
    return y * env


def _kick(dur=0.25):
    t = np.arange(int(dur * RATE)) / RATE
    f = 45 + 95 * np.exp(-30 * t)                   # 높은 음에서 뚝 떨어지는 '쿵'
    return np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-12 * t)


def _hat(dur=0.05, seed=0):
    noise = np.random.default_rng(seed).uniform(-1, 1, int(dur * RATE))
    noise = np.diff(noise, prepend=0.0)             # 낮은 소리를 깎아 '칙' 소리로
    return noise * np.exp(-np.arange(noise.size) / RATE * 80)


def _add(buf, sound, start, gain, wrap=True):
    """buf 의 start 샘플 위치에 sound 를 더한다. wrap 이면 끝을 넘친 꼬리를 앞에 이어 붙여 반복이 끊기지 않게 한다."""
    start %= buf.size
    end = start + sound.size
    if end <= buf.size:
        buf[start:end] += gain * sound
    else:
        cut = buf.size - start
        buf[start:] += gain * sound[:cut]
        if wrap:
            buf[:sound.size - cut] += gain * sound[cut:]


def make_bgm(bpm, intense=0):
    """A 단조 8마디 반복. 베이스가 쉬지 않고 달리고 시계 초침 같은 하이햇이 긴장감을 만든다."""
    beat = 60.0 / bpm
    step = beat / 4                                  # 16분음표
    bars = 8
    buf = np.zeros(int(round(bars * 16 * step * RATE)))
    at = lambda i: int(round(i * step * RATE))      # 16분음표 번호 -> 샘플 위치

    roots = [45, 45, 41, 40, 45, 45, 41, 44]        # A A F E A A F G#  (마지막 마디가 다시 처음으로 끌어당김)
    for bar, root in enumerate(roots):
        base = bar * 16
        # 베이스 : 8분음표 연타, 4박째에 옥타브 위로 튀어 긴박하게
        for k in range(8):
            note = root + (12 if k in (3, 7) else 0)
            _add(buf, _tone(_freq(note), step * 2.2, "saw", decay=9), at(base + k * 2), 0.32)
        # 킥 : 매 박
        for k in range(4):
            _add(buf, _kick(), at(base + k * 4), 0.55)
        # 하이햇 : 16분음표, 엇박 강조
        for k in range(16):
            _add(buf, _hat(seed=bar * 16 + k), at(base + k), 0.10 if k % 2 else 0.05)
        # 위쪽 아르페지오 : 단조 화음을 짧게 찍는다 (뒤 4마디부터, 3단계는 처음부터)
        if bar >= 4 or intense >= 2:
            chord = [0, 3, 7, 12] if root != 44 else [0, 3, 6, 9]     # G# 는 감화음으로 불안하게
            for k in range(16 if intense >= 1 else 8):
                note = root + 24 + chord[k % 4]
                pos = base + (k if intense >= 1 else k * 2)
                _add(buf, _tone(_freq(note), step * 1.5, "square", decay=18), at(pos), 0.07)
        # 마디 끝 스네어 쪽 '탁' 두 번 (긴장감 강조)
        if bar % 2 == 1:
            for k in (14, 15):
                _add(buf, _hat(0.12, seed=1000 + bar * 2 + k), at(base + k), 0.22)

    # 낮게 깔리는 지속음 (A 음, 살짝 떨림)
    t = np.arange(buf.size) / RATE
    buf += 0.05 * np.sin(2 * np.pi * _freq(33) * t) * (0.7 + 0.3 * np.sin(2 * np.pi * t / (beat * 8)))
    return buf


def make_start():
    """조종 시작 : 올라가는 소리 뒤에 '쿵'"""
    dur = 0.9
    t = np.arange(int(dur * RATE)) / RATE
    f = 200 + 900 * (t / dur) ** 2
    rise = np.sin(2 * np.pi * np.cumsum(f) / RATE) * (t / dur) ** 1.5 * 0.25
    hit = np.zeros(int(0.8 * RATE))
    _add(hit, _kick(0.6), 0, 1.0, wrap=False)
    _add(hit, _tone(_freq(33), 0.8, "saw", decay=4), 0, 0.5, wrap=False)
    return np.concatenate([rise, hit])


def make_finish():
    """게임 종료 : 장조 팡파르"""
    buf = np.zeros(int(2.2 * RATE))
    for i, note in enumerate((60, 64, 67)):
        _add(buf, _tone(_freq(note), 0.4, "square", decay=6), int(i * 0.14 * RATE), 0.25, wrap=False)
    for note in (60, 64, 67, 72):
        _add(buf, _tone(_freq(note), 1.7, "square", decay=2.2), int(0.45 * RATE), 0.16, wrap=False)
    _add(buf, _kick(0.5), int(0.45 * RATE), 0.6, wrap=False)
    return buf


def make_lobby(bpm=100):
    """시작 / 입장 화면 : 밝고 가벼운 장조 아르페지오 (C - Am - F - G)"""
    beat = 60.0 / bpm
    step = beat / 4
    buf = np.zeros(int(round(8 * 16 * step * RATE)))
    at = lambda i: int(round(i * step * RATE))
    roots = [60, 57, 53, 55, 60, 57, 53, 55]
    for bar, root in enumerate(roots):
        base = bar * 16
        chord = [0, 4, 7, 12] if root in (60, 53, 55) else [0, 3, 7, 12]
        for k in range(8):                           # 8분음표 아르페지오
            note = root + chord[[0, 1, 2, 3, 2, 1, 2, 3][k]]
            _add(buf, _tone(_freq(note), step * 3, "sine", decay=5), at(base + k * 2), 0.22)
        _add(buf, _tone(_freq(root - 24), beat * 3.5, "saw", decay=1.5), at(base), 0.12)   # 베이스
        for k in (0, 8):
            _add(buf, _kick(0.2), at(base + k), 0.25)
        for k in (4, 12):
            _add(buf, _hat(0.08, seed=2000 + bar * 2 + k), at(base + k), 0.10)
    return buf


def make_beep(high=False):
    """카운트다운 '삐' (마지막은 높은 음)"""
    return _tone(1320 if high else 880, 0.25, "sine", decay=10)


def make_timeover():
    """시간 초과 '빠-밤' 부저 (낮아지는 두 음)"""
    buf = np.zeros(int(1.2 * RATE))
    for i, (note, dur) in enumerate(((52, 0.28), (47, 0.8))):
        tone = _tone(_freq(note), dur, "square", decay=2.5) + 0.6 * _tone(_freq(note - 12), dur, "saw", decay=2.5)
        _add(buf, tone, int(i * 0.32 * RATE), 0.5, wrap=False)
    return buf


def make_shutter():
    """카메라 셔터 '찰칵'"""
    click = np.concatenate([_hat(0.04, seed=7), np.zeros(int(0.06 * RATE)), _hat(0.07, seed=8)])
    return click + 0.3 * np.concatenate([_tone(2400, 0.04, "sine", decay=60), np.zeros(click.size - int(0.04 * RATE))])


def make_join():
    """입장 완료 '띠링'"""
    buf = np.zeros(int(0.7 * RATE))
    for i, note in enumerate((76, 81, 88)):
        _add(buf, _tone(_freq(note), 0.45, "square", decay=8), int(i * 0.08 * RATE), 0.3, wrap=False)
    return buf


def _write(path, data):
    data = data / max(np.max(np.abs(data)), 1e-9) * 0.9
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((data * 32767).astype("<i2").tobytes())


def ensure_sounds():
    """필요한 WAV 를 만들어 두고 {이름: 경로} 를 돌려준다"""
    makers = {f"bgm_stage{i + 1}": (lambda bpm=bpm, i=i: make_bgm(bpm, intense=i))
              for i, bpm in enumerate(STAGE_BPM)}
    makers.update(start=make_start, finish=make_finish, bgm_lobby=make_lobby,
                  beep=make_beep, beep_high=lambda: make_beep(True), shutter=make_shutter, join=make_join,
                  timeover=make_timeover)
    stamp = SOUND_DIR / f".v{SYNTH_VERSION}"
    paths = {}
    for name, maker in makers.items():
        path = SOUND_DIR / f"{name}.wav"
        if not path.exists() or not stamp.exists():
            _write(path, maker())
        paths[name] = path
    stamp.touch()
    return paths


# ---------------------------------------------------------------------------
# 재생 (Qt)
# ---------------------------------------------------------------------------
try:
    from PyQt6.QtCore import QObject, QUrl
    from PyQt6.QtMultimedia import QSoundEffect
except ImportError:              # QtMultimedia 가 없으면 소리 없이 진행
    QSoundEffect = None
    QObject = object


class GameSound(QObject):
    """play(stage) : 시작 효과음 + 단계별 배경음악 반복 / stop() / finish() / set_muted()"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.available = False
        self.error = ""
        self.muted = False
        self.effects = {}
        if QSoundEffect is None:
            self.error = "PyQt6 QtMultimedia 를 찾을 수 없어 소리를 끕니다"
            return
        try:
            paths = ensure_sounds()
        except OSError as exc:
            self.error = f"소리 파일을 만들지 못했습니다: {exc}"
            return
        if CUSTOM_BGM:
            custom = Path(CUSTOM_BGM)
            custom = custom if custom.is_absolute() else Path(__file__).parent / custom
            if custom.exists():
                for i in range(len(STAGE_BPM)):     # 게임 중 음악만 바꾼다 (대기 화면 음악은 그대로)
                    paths[f"bgm_stage{i + 1}"] = custom
            else:
                self.error = f"CUSTOM_BGM 파일이 없어 합성 음악을 씁니다: {custom}"
        for name, path in paths.items():
            fx = QSoundEffect(self)
            fx.setSource(QUrl.fromLocalFile(str(path.resolve())))
            is_bgm = name.startswith("bgm")
            fx.setVolume(BGM_VOLUME if is_bgm else SFX_VOLUME)
            if is_bgm:
                fx.setLoopCount(QSoundEffect.Loop.Infinite.value)
            self.effects[name] = fx
        self.available = True

    def _bgm(self, stage):
        stage = min(max(int(stage), 1), len(STAGE_BPM))
        return self.effects.get(f"bgm_stage{stage}")

    def play(self, stage=1):
        if not self.available:
            return
        self.stop()
        self.effects["start"].play()
        self._bgm(stage).play()

    def stop(self):
        for name, fx in self.effects.items():
            if name.startswith("bgm"):
                fx.stop()

    def finish(self):
        if self.available:
            self.stop()
            self.effects["finish"].play()

    def lobby(self):
        """시작 / 입장 화면 음악 (이미 나오고 있으면 그대로)"""
        fx = self.effects.get("bgm_lobby")
        if fx is not None and not fx.isPlaying():
            self.stop()
            fx.play()

    def sfx(self, name):
        """효과음 한 번 : beep / beep_high / shutter / join / start / finish / timeover"""
        fx = self.effects.get(name)
        if fx is not None:
            fx.play()

    def set_muted(self, muted):
        self.muted = bool(muted)
        for fx in self.effects.values():
            fx.setMuted(self.muted)


if __name__ == "__main__":       # 소리 파일만 만들어 보기 : python bgm.py
    for n, p in ensure_sounds().items():
        print(f"{n:12s} {p}  ({p.stat().st_size // 1024} KB)")
