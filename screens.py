"""게임 느낌을 내는 화면들 (game_ui.GameWindow 가 사용)

  TitleScreen   시작 화면     : 움직이는 배경, 큰 제목, '손을 흔들거나 Enter 로 시작'
  LobbyScreen   플레이어 입장 : 카메라로 얼굴 사진을 찍고 이름을 정한다 (3, 2, 1, 찰칵)
  ResultScreen  결과 화면     : 우승자 사진 + 꽃가루, 다시 하기 / 새 플레이어 / 처음으로

  make_avatar(image, size, color)  사진을 동그랗게 자르고 플레이어 색 테두리를 두른다
"""
import math
import random

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen,
                         QPixmap, QRadialGradient)
from PyQt6.QtWidgets import (QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QSizePolicy, QVBoxLayout, QWidget)

GAME_TITLE = "YoongBot 챌린지"
GAME_SUBTITLE = "손짓으로 로봇팔을 조종해 움직이는 바구니에 공깃돌을 넣어라!"
COUNTDOWN_S = 3                 # 사진 찍기 전 카운트다운 (초)
FACE_BOX = (0.5, 0.56, 0.74)    # 사진 찍는 영역 : 가운데 x, 가운데 y, 한 변 (영상 높이 대비). 위쪽 상태 바를 피한다

BG_TOP, BG_BOTTOM = "#141A33", "#2B1846"
GOLD = "#FFC83D"


# ---------------------------------------------------------------------------
# 공용
# ---------------------------------------------------------------------------
def face_rect(w, h):
    cx, cy, side = FACE_BOX
    s = side * h
    return QRectF(cx * w - s / 2, cy * h - s / 2, s, s)


def crop_face(image):
    """카메라 영상에서 안내 원 안쪽 정사각형을 잘라 낸다"""
    r = face_rect(image.width(), image.height()).toRect().intersected(image.rect())
    return image.copy(r)


def make_avatar(image, size, color="#888888", ring=None, placeholder="?"):
    """동그란 프로필 사진 (사진이 없으면 placeholder 글자). 투명 배경 QImage"""
    ring = ring if ring is not None else max(3, size // 22)
    out = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    inner = QRectF(ring, ring, size - 2 * ring, size - 2 * ring)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QRectF(0, 0, size, size))
    path = QPainterPath()
    path.addEllipse(inner)
    p.setClipPath(path)
    if image is not None and not image.isNull():
        p.drawImage(inner, image.scaled(int(inner.width()), int(inner.height()),
                                        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation))
    else:
        bg = QColor(color)
        bg.setAlpha(38)
        p.fillRect(inner, QColor("white"))
        p.fillRect(inner, bg)
        p.setPen(QColor(color))
        f = QFont("Malgun Gothic")
        f.setPixelSize(int(size * 0.45))
        f.setBold(True)
        p.setFont(f)
        p.drawText(inner, Qt.AlignmentFlag.AlignCenter, placeholder)
    p.end()
    return out


def _shadow(widget, blur=24, alpha=110):
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, 4)
    eff.setColor(QColor(0, 0, 0, alpha))
    widget.setGraphicsEffect(eff)


BIG_BUTTON = """
QPushButton {{ background:{bg}; color:{fg}; border:none; border-radius:{r}px;
              font-size:{fs}px; font-weight:800; padding:{pad}px 34px; }}
QPushButton:hover {{ background:{hover}; }}
QPushButton:disabled {{ background:rgba(255,255,255,0.12); color:rgba(255,255,255,0.35); }}
"""


def big_button(text, bg=GOLD, fg="#1B1B1B", hover="#FFD866", fs=24, pad=16):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setStyleSheet(BIG_BUTTON.format(bg=bg, fg=fg, hover=hover, fs=fs, pad=pad, r=16))   # 높이 절반보다 크면 Qt 가 무시한다
    return b


def ghost_button(text):
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    b.setStyleSheet("QPushButton { background:rgba(255,255,255,0.08); color:#E6E8F0; border:1px solid "
                    "rgba(255,255,255,0.25); border-radius:18px; font-size:15px; padding:9px 20px; }"
                    "QPushButton:hover { background:rgba(255,255,255,0.18); }")
    return b


class ArcadeBackground(QWidget):
    """보라 / 남색 그라데이션 위로 동그라미가 천천히 떠오르는 배경 (자식 위젯은 그 위에 올린다)"""

    def __init__(self, parent=None):
        super().__init__(parent)
        rnd = random.Random(3)
        self.bubbles = [(rnd.random(), rnd.random(), 20 + rnd.random() * 90, 0.02 + rnd.random() * 0.05,
                         rnd.choice(["#2F6FED", "#E8590C", GOLD, "#9B5DE5"])) for _ in range(18)]
        self.phase = 0.0
        self.anim = QTimer(self)
        self.anim.setInterval(40)
        self.anim.timeout.connect(self._step)

    def showEvent(self, e):
        self.anim.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.anim.stop()
        super().hideEvent(e)

    def _step(self):
        self.phase += 0.04
        self.update()

    def paint_background(self, p):
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0, QColor(BG_TOP))
        g.setColorAt(1, QColor(BG_BOTTOM))
        p.fillRect(self.rect(), g)
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, r, speed, color in self.bubbles:
            yy = (y - self.phase * speed) % 1.2 - 0.1
            c = QColor(color)
            c.setAlpha(40)
            p.setBrush(c)
            p.drawEllipse(QPointF(x * self.width() + 18 * math.sin(self.phase + x * 9), yy * self.height()), r, r)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_background(p)


# ---------------------------------------------------------------------------
# 시작 화면
# ---------------------------------------------------------------------------
class TitleScreen(ArcadeBackground):
    start_clicked = pyqtSignal()
    skip_clicked = pyqtSignal()             # 입장 없이 바로 게임 화면 (관리자용)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 30, 40, 30)
        top = QHBoxLayout()
        top.addStretch(1)
        self.lbl_status = QLabel()
        self.lbl_status.setStyleSheet("color:#C9CEDA; font-size:14px;")
        top.addWidget(self.lbl_status)
        lay.addLayout(top)
        lay.addStretch(2)

        self.lbl_robot = QLabel("🤖")
        self.lbl_robot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_robot.setStyleSheet("font-size:96px; background:transparent;")
        lay.addWidget(self.lbl_robot)
        title = QLabel(GAME_TITLE)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"color:{GOLD}; font-size:78px; font-weight:900; letter-spacing:4px;")
        _shadow(title, 30, 160)
        lay.addWidget(title)
        sub = QLabel(GAME_SUBTITLE)
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub.setStyleSheet("color:#E6E8F0; font-size:24px; font-weight:600;")
        lay.addWidget(sub)
        lay.addSpacing(36)

        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_start = big_button("▶  게임 시작", fs=28, pad=18)
        self.btn_start.clicked.connect(self.start_clicked)
        _shadow(self.btn_start)
        row.addWidget(self.btn_start)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addSpacing(18)
        self.lbl_hint = QLabel("✋ 카메라에 손을 흔들거나 Enter 를 누르세요")
        self.lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_hint)
        lay.addStretch(3)

        how = QLabel("✊ 주먹 = 집기   ·   ✋ 보자기 = 놓기   ·   손 이동 = 로봇 이동   ·   ☝ / ✌ = 앞 / 뒤")
        how.setAlignment(Qt.AlignmentFlag.AlignCenter)
        how.setStyleSheet("color:#AEB4C6; font-size:16px;")
        lay.addWidget(how)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.btn_skip = ghost_button("관리자 화면 ▸")
        self.btn_skip.clicked.connect(self.skip_clicked)
        bottom.addWidget(self.btn_skip)
        lay.addLayout(bottom)
        self._step()

    def _step(self):
        super()._step()
        a = int(140 + 115 * (0.5 + 0.5 * math.sin(self.phase * 2.2)))   # 깜빡이는 안내 문구
        self.lbl_hint.setStyleSheet(f"color:rgba(255,255,255,{a}); font-size:20px; font-weight:600;")

    def set_status(self, html):
        self.lbl_status.setText(html)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.start_clicked.emit()
        else:
            super().keyPressEvent(e)


# ---------------------------------------------------------------------------
# 플레이어 입장
# ---------------------------------------------------------------------------
class LobbyCamera(QWidget):
    """카메라 영상 + 얼굴 안내 원 + 큰 카운트다운 숫자 + 찰칵 할 때 하얀 번쩍임"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image = None
        self.placeholder = "카메라 꺼짐"
        self.count = 0
        self.flash = 0.0
        self.color = GOLD
        self.caption = ""
        self.setMinimumSize(480, 360)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_image(self, image):
        self.image = image
        self.update()

    def clear(self, text):
        self.image = None
        self.placeholder = text
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 22, 22)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor("#0D1020"))
        if self.image is None or self.image.isNull():
            p.setPen(QColor("#9AA3AD"))
            f = p.font(); f.setPixelSize(20); p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.placeholder)
            return
        iw, ih = self.image.width(), self.image.height()
        s = min(self.width() / iw, self.height() / ih)
        target = QRectF((self.width() - iw * s) / 2, (self.height() - ih * s) / 2, iw * s, ih * s)
        p.drawImage(target, self.image)
        # 안내 원 바깥은 어둡게
        fr = face_rect(iw, ih)
        circle = QRectF(target.left() + fr.left() * s, target.top() + fr.top() * s, fr.width() * s, fr.height() * s)
        shade = QPainterPath()
        shade.addRect(target)
        hole = QPainterPath()
        hole.addEllipse(circle)
        p.fillPath(shade.subtracted(hole), QColor(0, 0, 0, 120))
        pen = QPen(QColor(self.color), 5)
        pen.setStyle(Qt.PenStyle.DashLine if not self.count else Qt.PenStyle.SolidLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(circle)
        if self.caption:
            f = p.font(); f.setPixelSize(22); f.setBold(True); p.setFont(f)
            r = QRectF(target.left(), circle.bottom() + 6, target.width(), 40)
            p.setPen(QColor("white"))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.caption)
        if self.count:
            f = p.font(); f.setPixelSize(int(circle.height() * 0.55)); f.setBold(True); p.setFont(f)
            p.setPen(QColor(255, 255, 255, 230))
            p.drawText(circle, Qt.AlignmentFlag.AlignCenter, str(self.count))
        if self.flash > 0:
            p.fillRect(self.rect(), QColor(255, 255, 255, int(255 * self.flash)))


class PlayerCard(QWidget):
    """플레이어 한 명 : 사진, 이름, 입장 상태, 촬영 버튼"""
    shoot = pyqtSignal(str)

    def __init__(self, player, color, parent=None):
        super().__init__(parent)
        self.player = player
        self.color = color
        self.photo = None
        self.active = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(16)
        self.lbl_photo = QLabel()
        self.lbl_photo.setFixedSize(120, 120)
        lay.addWidget(self.lbl_photo)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.lbl_tag = QLabel(f"PLAYER {player}")
        self.lbl_tag.setStyleSheet(f"color:{color}; font-size:15px; font-weight:900; letter-spacing:2px;"
                                   "background:transparent;")
        col.addWidget(self.lbl_tag)
        self.name = QLineEdit(f"플레이어 {player}")
        self.name.setMaxLength(12)
        self.name.setStyleSheet("QLineEdit { background:rgba(255,255,255,0.10); color:white; border:none;"
                                f" border-bottom:2px solid {color}; font-size:24px; font-weight:800; padding:4px 2px; }}")
        col.addWidget(self.name)
        row = QHBoxLayout()
        self.lbl_state = QLabel()
        row.addWidget(self.lbl_state, 1)
        self.btn = QPushButton()
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn.clicked.connect(lambda: self.shoot.emit(self.player))
        row.addWidget(self.btn)
        col.addLayout(row)
        lay.addLayout(col, 1)
        self.refresh()

    @property
    def joined(self):
        return self.photo is not None

    def set_photo(self, image):
        self.photo = image
        self.refresh()

    def set_active(self, on):
        self.active = on
        self.refresh()

    def refresh(self):
        self.lbl_photo.setPixmap(QPixmap.fromImage(make_avatar(self.photo, 120, self.color)))
        if self.joined:
            state, btn = "<span style='color:#4ADE80'>✔ 입장 완료</span>", "다시 찍기"
        elif self.active:
            state, btn = f"<span style='color:{GOLD}'>● 촬영 차례</span>", "📸 촬영"
        else:
            state, btn = "<span style='color:#8A90A6'>대기 중</span>", "📸 촬영"
        self.lbl_state.setText(state)
        self.lbl_state.setStyleSheet("font-size:16px; font-weight:700; background:transparent;")
        self.btn.setText(btn)
        self.btn.setStyleSheet(
            f"QPushButton {{ background:{self.color if self.active and not self.joined else 'rgba(255,255,255,0.10)'};"
            " color:white; border:none; border-radius:14px; font-size:15px; font-weight:700; padding:8px 16px; }"
            "QPushButton:hover { background:rgba(255,255,255,0.25); }")
        border = self.color if self.active or self.joined else "rgba(255,255,255,0.12)"
        self.setStyleSheet(f"PlayerCard {{ background:rgba(255,255,255,0.06); border:3px solid {border};"
                           " border-radius:20px; }")


class LobbyScreen(ArcadeBackground):
    """카메라 앞에서 한 명씩 사진을 찍어 입장한다. 모두 입장하면 '게임 시작'"""
    start_game = pyqtSignal(dict)           # {플레이어: (이름, 사진 QImage 또는 None)}
    back = pyqtSignal()
    camera_request = pyqtSignal()           # 카메라 켜기 요청

    def __init__(self, players, colors, sound=None, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.players = tuple(players)
        self.colors = colors
        self.sound = sound
        self.frame = None
        self.shooting = None                # 지금 카운트다운 중인 플레이어
        self.count = 0
        self.flash_timer = QTimer(self)
        self.flash_timer.setInterval(30)
        self.flash_timer.timeout.connect(self._fade_flash)
        self.count_timer = QTimer(self)
        self.count_timer.setInterval(1000)
        self.count_timer.timeout.connect(self._tick)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(36, 24, 36, 24)
        lay.setSpacing(16)
        head = QHBoxLayout()
        btn_back = ghost_button("◂ 처음으로")
        btn_back.clicked.connect(self._back)
        head.addWidget(btn_back)
        head.addStretch(1)
        title = QLabel("플레이어 입장")
        title.setStyleSheet(f"color:{GOLD}; font-size:40px; font-weight:900;")
        head.addWidget(title)
        head.addStretch(1)
        self.btn_camera = ghost_button("카메라 켜기")
        self.btn_camera.clicked.connect(self.camera_request)
        head.addWidget(self.btn_camera)
        lay.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(24)
        lay.addLayout(body, 1)
        self.view = LobbyCamera()
        body.addWidget(self.view, 3)
        side = QVBoxLayout()
        side.setSpacing(16)
        body.addLayout(side, 2)
        self.cards = {}
        for pl in self.players:
            card = PlayerCard(pl, colors.get(pl, "#888"))
            card.shoot.connect(self.shoot)
            card.name.textChanged.connect(lambda _: self.refresh())
            side.addWidget(card)
            self.cards[pl] = card
        side.addStretch(1)
        self.lbl_hint = QLabel()
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_hint.setStyleSheet("color:#E6E8F0; font-size:18px; font-weight:600;")
        side.addWidget(self.lbl_hint)
        self.btn_go = big_button("게임 시작  ▶", fs=26)
        self.btn_go.clicked.connect(self._go)
        side.addWidget(self.btn_go)
        self.btn_nophoto = ghost_button("사진 없이 시작")
        self.btn_nophoto.clicked.connect(self._go)
        side.addWidget(self.btn_nophoto, 0, Qt.AlignmentFlag.AlignHCenter)
        self.refresh()

    # ---------- 외부 입력 ----------
    def reset(self, names=None):
        self.cancel()
        for pl, card in self.cards.items():
            card.set_photo(None)
            if names and pl in names:
                card.name.setText(names[pl])
        self.refresh()

    def set_frame(self, image):
        self.frame = image
        self.view.set_image(image)

    def set_camera(self, running, text="카메라 꺼짐"):
        if not running:
            self.frame = None
            self.view.clear(text + "\n\n위쪽 '카메라 켜기'를 누르거나 사진 없이 시작할 수 있어요")
        self.btn_camera.setVisible(not running)
        self.refresh()

    def next_player(self):
        return next((pl for pl in self.players if not self.cards[pl].joined), None)

    @property
    def all_joined(self):
        return self.next_player() is None

    def trigger(self):
        """손 흔들기 / Space : 다음 사람 촬영, 모두 입장했으면 게임 시작"""
        if self.shooting:
            return
        if self.all_joined:
            self._go()
        else:
            self.shoot(self.next_player())

    # ---------- 촬영 ----------
    def shoot(self, player):
        if self.shooting or self.frame is None:
            return
        self.shooting = player
        self.count = COUNTDOWN_S
        self._beep(False)
        self.count_timer.start()
        self.refresh()

    def cancel(self):
        self.count_timer.stop()
        self.shooting = None
        self.count = 0

    def _tick(self):
        self.count -= 1
        if self.count > 0:
            self._beep(False)
        else:
            self.count_timer.stop()
            self._capture()
        self.refresh()

    def _capture(self):
        player, self.shooting = self.shooting, None
        if self.frame is None or player is None:
            return
        self.cards[player].set_photo(crop_face(self.frame))
        self._play("shutter")
        QTimer.singleShot(250, lambda: self._play("join"))
        self.view.flash = 1.0
        self.flash_timer.start()

    def _fade_flash(self):
        self.view.flash = max(0.0, self.view.flash - 0.08)
        self.view.update()
        if self.view.flash <= 0:
            self.flash_timer.stop()

    def _beep(self, high):
        self._play("beep_high" if high else "beep")

    def _play(self, name):
        if self.sound is not None:
            self.sound.sfx(name)

    def _go(self):
        self.cancel()
        result = {pl: (card.name.text().strip() or f"플레이어 {pl}", card.photo) for pl, card in self.cards.items()}
        self.start_game.emit(result)

    def _back(self):
        self.cancel()
        self.back.emit()

    def refresh(self):
        nxt = self.next_player()
        target = self.shooting or nxt
        for pl, card in self.cards.items():
            card.set_active(pl == target)
            card.btn.setEnabled(self.frame is not None and not self.shooting)
        color = self.colors.get(target, GOLD) if target else "#4ADE80"
        self.view.color = color
        self.view.count = self.count if self.shooting else 0
        if self.shooting:
            name = self.cards[self.shooting].name.text()
            self.view.caption = f"{name}  준비하세요!"
            hint = "얼굴을 동그라미 안에 맞춰 주세요 📸"
        elif nxt:
            self.view.caption = f"{self.cards[nxt].name.text()} 차례"
            hint = ("✋ 손을 흔들거나 Space / 📸 버튼을 누르면 3초 뒤 찰칵!" if self.frame is not None
                    else "카메라를 켜면 사진을 찍어 입장할 수 있어요")
        else:
            self.view.caption = "모두 입장 완료!"
            hint = "🎉 준비 끝! 손을 흔들거나 '게임 시작'을 누르세요"
        self.lbl_hint.setText(hint)
        self.btn_go.setEnabled(self.all_joined and not self.shooting)
        self.btn_nophoto.setVisible(not self.all_joined)
        self.view.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Space:
            self.trigger()
        elif e.key() == Qt.Key.Key_Escape:
            self.cancel()
            self.refresh()
        else:
            super().keyPressEvent(e)


# ---------------------------------------------------------------------------
# 결과 화면
# ---------------------------------------------------------------------------
class ResultScreen(ArcadeBackground):
    again = pyqtSignal()            # 같은 플레이어로 다시
    new_players = pyqtSignal()      # 새 플레이어 입장
    home = pyqtSignal()             # 처음 화면
    board = pyqtSignal()            # 점수판으로 돌아가기 (관리자 정정용)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.confetti = []
        self.rnd = random.Random()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 30, 40, 30)
        lay.setSpacing(12)
        lay.addStretch(1)
        self.lbl_title = QLabel()
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_title.setStyleSheet(f"color:{GOLD}; font-size:64px; font-weight:900;")
        _shadow(self.lbl_title, 30, 160)
        lay.addWidget(self.lbl_title)
        self.row = QHBoxLayout()
        self.row.setSpacing(60)
        lay.addLayout(self.row)
        self.lbl_detail = QLabel()
        self.lbl_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_detail.setStyleSheet("color:#C9CEDA; font-size:18px;")
        lay.addWidget(self.lbl_detail)
        lay.addSpacing(20)
        btns = QHBoxLayout()
        btns.addStretch(1)
        for text, sig, main in (("🔁  다시 하기", self.again, True), ("👥  새 플레이어", self.new_players, False),
                                ("🏠  처음으로", self.home, False)):
            b = big_button(text, fs=22, pad=12) if main else ghost_button(text)
            b.clicked.connect(sig)
            btns.addWidget(b)
        btns.addStretch(1)
        lay.addLayout(btns)
        lay.addStretch(1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        b = ghost_button("점수판 보기 ▸")
        b.clicked.connect(self.board)
        bottom.addWidget(b)
        lay.addLayout(bottom)
        self.player_widgets = []

    def show_result(self, game, photos, colors):
        """game : GameState, photos : {플레이어: QImage 또는 None}"""
        for w in self.player_widgets:
            self.row.removeWidget(w)
            w.deleteLater()
        self.player_widgets = []
        winners = game.winners()
        tie = len(winners) != 1
        self.lbl_title.setText(f"🏆  {game.names[winners[0]]} 승리!" if not tie
                               else "🤝  무승부!" if winners else "게임 종료")
        self.row.addStretch(1)
        for pl in sorted(game.players, key=lambda q: -game.total(q)):
            win = pl in winners
            box = QWidget()
            col = QVBoxLayout(box)
            col.setSpacing(6)
            size = 230 if win and not tie else 170
            crown = QLabel("👑" if win and not tie else " ")
            crown.setAlignment(Qt.AlignmentFlag.AlignCenter)
            crown.setStyleSheet("font-size:48px; background:transparent;")
            col.addWidget(crown)
            pic = QLabel()
            pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pic.setPixmap(QPixmap.fromImage(make_avatar(photos.get(pl), size,
                                                        GOLD if win and not tie else colors.get(pl, "#888"))))
            col.addWidget(pic)
            name = QLabel(game.names[pl])
            name.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name.setStyleSheet(f"color:{colors.get(pl, 'white')}; font-size:28px; font-weight:800;")
            col.addWidget(name)
            score = QLabel(f"{game.total(pl)} / {game.stages} 단계")
            score.setAlignment(Qt.AlignmentFlag.AlignCenter)
            score.setStyleSheet(f"color:white; font-size:{44 if win else 34}px; font-weight:900;")
            col.addWidget(score)
            self.row.addWidget(box)
            self.player_widgets.append(box)
        self.row.addStretch(1)
        stages = "   ·   ".join(
            f"{s}단계  " + " : ".join("✓" if game.scores[pl][s - 1] else "—" for pl in game.players)
            for s in range(1, game.stages + 1))
        self.lbl_detail.setText(stages)
        self.confetti = [[self.rnd.random(), -self.rnd.random() * 1.2, 0.004 + self.rnd.random() * 0.008,
                          self.rnd.random() * 6.28, self.rnd.choice([GOLD, "#2F6FED", "#E8590C", "#4ADE80", "#F472B6"])]
                         for _ in range(120)]

    def _step(self):
        super()._step()
        for c in self.confetti:
            c[1] += c[2]
            c[3] += 0.15
            if c[1] > 1.05:
                c[1] = -0.05

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_background(p)
        glow = QRadialGradient(QPointF(self.width() / 2, self.height() * 0.45), self.height() * 0.5)
        glow.setColorAt(0, QColor(255, 200, 61, 60))
        glow.setColorAt(1, QColor(255, 200, 61, 0))
        p.fillRect(self.rect(), QBrush(glow))
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, _v, rot, color in self.confetti:
            p.save()
            p.translate(x * self.width() + 20 * math.sin(rot), y * self.height())
            p.rotate(math.degrees(rot))
            p.setBrush(QColor(color))
            p.drawRect(QRectF(-5, -3, 10 * abs(math.cos(rot)) + 2, 6))
            p.restore()
