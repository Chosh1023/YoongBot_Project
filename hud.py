"""게임 화면 HUD (격투 게임처럼)

  HudBar       위쪽 바 : 양쪽 끝 플레이어 사진 + 가운데로 차오르는 단계 게이지 + 가운데 VS / 단계 / 타이머
  StageOverlay 카메라 화면 위 : 현재 플레이어 색 네온 테두리, 깜빡이는 안내 문구, GO! / SUCCESS! 같은 큰 글자 연출

  둘 다 직접 그리므로(QPainter) Qt 위젯 스타일과 상관없이 같은 모양으로 나온다.
  상태는 dict 로 받는다 (game_ui.GamePanel._hud_state 참고).
"""
import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                         QRadialGradient)
from PyQt6.QtWidgets import QSizePolicy, QWidget

GOLD = "#FFC83D"
DISPLAY_FONT = "Segoe UI Black"         # 영문 큰 글자 (없으면 Qt 가 비슷한 글꼴로 대신한다)
KOREAN_FONT = "Malgun Gothic"


def _font(family, px, bold=True, italic=False):
    f = QFont(family)
    f.setPixelSize(max(1, int(px)))
    f.setBold(bold)
    f.setItalic(italic)
    return f


def _alpha(color, a):
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def outlined_text(p, rect, text, font, fill, outline="#000000", width=6, align=Qt.AlignmentFlag.AlignCenter):
    """테두리 있는 큰 글자 (게임 자막 느낌)"""
    path = QPainterPath()
    fm_rect = QRectF(rect)
    p.setFont(font)
    br = p.fontMetrics().boundingRect(text)
    if align & Qt.AlignmentFlag.AlignHCenter or align == Qt.AlignmentFlag.AlignCenter:
        x = fm_rect.center().x() - br.width() / 2
    elif align & Qt.AlignmentFlag.AlignRight:
        x = fm_rect.right() - br.width()
    else:
        x = fm_rect.left()
    y = fm_rect.center().y() + p.fontMetrics().ascent() / 2 - p.fontMetrics().descent() / 2
    path.addText(QPointF(x, y), font, text)
    p.setPen(QPen(QColor(outline), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor(fill)) if isinstance(fill, str) else QBrush(fill))
    p.drawPath(path)


def _skew_rect(x, y, w, h, skew):
    """평행사변형 (게이지 칸)"""
    path = QPainterPath()
    path.moveTo(x + skew, y)
    path.lineTo(x + w + skew, y)
    path.lineTo(x + w - skew, y + h)
    path.lineTo(x - skew, y + h)
    path.closeSubpath()
    return path


# ---------------------------------------------------------------------------
# 위쪽 HUD
# ---------------------------------------------------------------------------
class HudBar(QWidget):
    def __init__(self, scale=1.0, parent=None):
        super().__init__(parent)
        self.scale = scale
        self.state = None
        self._avatars = {}                  # 플레이어 -> (사진 id, 크기, QPixmap)
        self.setFixedHeight(int(118 * scale))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_state(self, state):
        self.state = state
        self.update()

    def _avatar(self, pl, size):
        photo = pl.get("photo")
        key = (id(photo), size, pl["accent"], pl["name"])
        cached = self._avatars.get(pl["id"])
        if cached and cached[0] == key:
            return cached[1]
        from screens import make_avatar        # screens 는 hud 를 쓰지 않는다 (순환 없음)
        pm = QPixmap.fromImage(make_avatar(photo, size * 2, pl["accent"], placeholder=pl["name"][:1] or pl["id"]))
        pm = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._avatars[pl["id"]] = (key, pm)
        return pm

    def paintEvent(self, _e):
        st = self.state
        if not st:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        s = self.scale
        w, h = self.width(), self.height()
        t = time.monotonic()
        players = st["players"]
        center_w = 190 * s
        side_w = (w - center_w) / 2
        for i, pl in enumerate(players[:2]):
            self._paint_side(p, pl, QRectF(0 if i == 0 else w - side_w, 0, side_w, h), mirror=(i == 1), t=t)
        self._paint_center(p, QRectF(side_w, 0, center_w, h), st, t)
        p.end()

    def _paint_side(self, p, pl, r, mirror, t):
        s = self.scale
        light, accent = pl["light"], pl["accent"]
        active = pl["current"] or pl["winner"]
        pulse = 0.5 + 0.5 * math.sin(t * 4)

        # 판 : 바깥쪽이 진하고 가운데로 갈수록 투명
        panel = QPainterPath()
        sk = 26 * s
        top, bot = r.top() + 10 * s, r.bottom() - 8 * s
        if not mirror:
            panel.moveTo(r.left() + 4 * s, top); panel.lineTo(r.right(), top)
            panel.lineTo(r.right() - sk, bot); panel.lineTo(r.left() + 4 * s, bot)
        else:
            panel.moveTo(r.left(), top); panel.lineTo(r.right() - 4 * s, top)
            panel.lineTo(r.right() - 4 * s, bot); panel.lineTo(r.left() + sk, bot)
        panel.closeSubpath()
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        strong, weak = _alpha(pl["color"], 0.55 if active else 0.22), _alpha(pl["color"], 0.04)
        g.setColorAt(0, weak if mirror else strong)
        g.setColorAt(1, strong if mirror else weak)
        p.fillPath(panel, g)
        if active:
            for k, a in ((10, 0.10 + 0.12 * pulse), (5, 0.25), (2.4, 0.95)):     # 네온 테두리
                p.strokePath(panel, QPen(_alpha(accent, a), k * s))
        else:
            p.strokePath(panel, QPen(_alpha("#FFFFFF", 0.10), 1.2 * s))

        # 사진
        size = int(84 * s)
        cy = r.center().y() + 1 * s
        ax = r.left() + 18 * s if not mirror else r.right() - 18 * s - size
        if active:
            glow = QRadialGradient(QPointF(ax + size / 2, cy), size * 0.85)
            glow.setColorAt(0, _alpha(accent, 0.55 * (0.6 + 0.4 * pulse)))
            glow.setColorAt(1, _alpha(accent, 0))
            p.setBrush(glow); p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(ax + size / 2, cy), size * 0.85, size * 0.85)
        p.drawPixmap(int(ax), int(cy - size / 2), self._avatar(pl, size))
        if pl["winner"]:
            p.setFont(_font("Segoe UI Emoji", 24 * s, bold=False))
            p.drawText(QRectF(ax, cy - size / 2 - 26 * s, size, 30 * s), Qt.AlignmentFlag.AlignCenter, "👑")

        # 이름 / 상태
        tw = r.width() - size - 80 * s
        tx = ax + size + 18 * s if not mirror else ax - 18 * s - tw       # 글자 영역 (사진 옆)
        align = Qt.AlignmentFlag.AlignLeft if not mirror else Qt.AlignmentFlag.AlignRight
        name_r = QRectF(tx, r.top() + 16 * s, tw, 34 * s)
        outlined_text(p, name_r, pl["name"], _font(KOREAN_FONT, 25 * s), "#FFFFFF", "#0B0E1C", 5 * s, align)
        p.setFont(_font(KOREAN_FONT, 13 * s))
        p.setPen(QColor(GOLD if pl["winner"] else light if pl["current"] else "#9AA1B5"))
        cap_r = QRectF(tx, r.top() + 50 * s, tw, 20 * s)
        p.drawText(cap_r, align | Qt.AlignmentFlag.AlignVCenter, pl["caption"])

        # 단계 게이지 (가운데 쪽으로 차오른다)
        n = pl["stages"]
        seg_h, gap, skew = 22 * s, 7 * s, 7 * s
        bar_w = min(tw - 70 * s, 330 * s)
        seg_w = (bar_w - gap * (n - 1)) / n
        by = r.top() + 78 * s
        bx = tx if not mirror else tx + tw - bar_w                           # 게이지 시작 (사진 쪽에 붙인다)
        for k in range(n):
            idx = k if not mirror else n - 1 - k         # 오른쪽 플레이어는 거울처럼
            x = bx + k * (seg_w + gap)
            seg = _skew_rect(x, by, seg_w, seg_h, -skew if mirror else skew)
            done = pl["scores"][idx]
            doing = idx + 1 == pl["level"] and pl["current"] and not done
            if done:
                fill = QLinearGradient(0, by, 0, by + seg_h)
                fill.setColorAt(0, QColor(GOLD if pl["winner"] else light).lighter(115))
                fill.setColorAt(1, QColor(GOLD if pl["winner"] else pl["color"]))
                p.fillPath(seg, fill)
                p.strokePath(seg, QPen(_alpha("#FFFFFF", 0.55), 1.2 * s))
            else:
                p.fillPath(seg, _alpha("#000000", 0.35))
                pen = QPen(_alpha(light, 0.45 + 0.55 * pulse) if doing else _alpha("#FFFFFF", 0.14), (2.4 if doing else 1.2) * s)
                p.strokePath(seg, pen)
            p.setFont(_font(DISPLAY_FONT, 12 * s))
            p.setPen(QColor("#1B1B1B" if done and pl["winner"] else "#FFFFFF" if done or doing else "#5D6378"))
            p.drawText(seg.boundingRect(), Qt.AlignmentFlag.AlignCenter, f"LV{idx + 1}")

        # 점수 (게이지 끝, 가운데 쪽)
        sx = bx + bar_w + 12 * s if not mirror else bx - 72 * s
        sr = QRectF(sx, by - 14 * s, 60 * s, 46 * s)
        outlined_text(p, sr, f"{pl['total']}", _font(DISPLAY_FONT, 38 * s, italic=True), accent, "#0B0E1C", 6 * s,
                      Qt.AlignmentFlag.AlignLeft if not mirror else Qt.AlignmentFlag.AlignRight)

    def _paint_center(self, p, r, st, t):
        s = self.scale
        c = QPointF(r.center().x(), r.top() + 52 * s)
        rad = 40 * s
        accent = st.get("accent", GOLD)
        glow = QRadialGradient(c, rad * 1.9)
        glow.setColorAt(0, _alpha(accent, 0.35))
        glow.setColorAt(1, _alpha(accent, 0))
        p.setBrush(glow); p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(c, rad * 1.9, rad * 1.9)
        disc = QRadialGradient(c, rad)
        disc.setColorAt(0, QColor("#2A2F55"))
        disc.setColorAt(1, QColor("#10132A"))
        p.setBrush(disc)
        p.setPen(QPen(QColor(GOLD), 3 * s))
        p.drawEllipse(c, rad, rad)
        outlined_text(p, QRectF(c.x() - rad, c.y() - rad, rad * 2, rad * 2), "VS",
                      _font(DISPLAY_FONT, 34 * s, italic=True), GOLD, "#3A1D00", 5 * s)
        # 아래 : 단계 + 타이머 / 상태
        chip = QRectF(r.center().x() - 80 * s, r.top() + 94 * s, 160 * s, 22 * s)
        p.setBrush(_alpha("#000000", 0.45)); p.setPen(QPen(_alpha(accent, 0.8), 1.2 * s))
        p.drawRoundedRect(chip, 11 * s, 11 * s)
        p.setFont(_font(DISPLAY_FONT, 12.5 * s))
        p.setPen(QColor("#FFFFFF"))
        p.drawText(chip, Qt.AlignmentFlag.AlignCenter, st.get("center", ""))


# ---------------------------------------------------------------------------
# 카메라 위 연출
# ---------------------------------------------------------------------------
class StageOverlay:
    """VideoView.hud 로 넣는다 : paint(p, 영상 영역, 위젯 전체 영역)"""
    TOAST_S = 1.4

    def __init__(self):
        self.color = GOLD
        self.message = ""           # 가운데 아래 큰 안내 (깜빡임)
        self.sub = ""               # 그 아래 작은 안내
        self.toast_text = ""
        self.toast_sub = ""
        self.toast_color = GOLD
        self.toast_at = 0.0
        self.toast_len = self.TOAST_S

    def toast(self, text, color=GOLD, sub="", duration=None):
        self.toast_text, self.toast_sub, self.toast_color = text, sub, color
        self.toast_len = duration or self.TOAST_S
        self.toast_at = time.monotonic()

    @property
    def animating(self):
        return bool(self.message) or time.monotonic() - self.toast_at < self.toast_len + 0.1

    def paint(self, p, video, full):
        t = time.monotonic()
        area = QRectF(full)
        s = max(0.6, min(area.width() / 900, area.height() / 560))
        pulse = 0.5 + 0.5 * math.sin(t * 3.2)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 네온 테두리 + 모서리 꺾쇠
        frame = QPainterPath()
        inset = area.adjusted(3, 3, -3, -3)
        frame.addRoundedRect(inset, 18, 18)
        for k, a in ((14, 0.08 + 0.08 * pulse), (7, 0.22), (3, 0.95)):
            p.strokePath(frame, QPen(_alpha(self.color, a), k))
        L = 46 * s
        pen = QPen(QColor("#FFFFFF"), 4 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        m = 18 * s
        for (x, y, dx, dy) in ((inset.left() + m, inset.top() + m, 1, 1), (inset.right() - m, inset.top() + m, -1, 1),
                               (inset.left() + m, inset.bottom() - m, 1, -1), (inset.right() - m, inset.bottom() - m, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + dx * L, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + dy * L))

        # 안내 문구 (아래쪽, 깜빡임)
        if self.message:
            band = QRectF(area.left(), area.bottom() - 150 * s, area.width(), 150 * s)
            g = QLinearGradient(0, band.top(), 0, band.bottom())
            g.setColorAt(0, _alpha("#000000", 0))
            g.setColorAt(1, _alpha("#000000", 0.75))
            p.fillRect(band, g)
            a = 0.55 + 0.45 * pulse
            outlined_text(p, QRectF(area.left(), band.top() + 40 * s, area.width(), 60 * s), self.message,
                          _font(KOREAN_FONT, 44 * s), _alpha("#FFFFFF", a), _alpha("#0B0E1C", a), 8 * s)
            if self.sub:
                p.setFont(_font(KOREAN_FONT, 17 * s))
                p.setPen(QColor("#C9CEDA"))
                p.drawText(QRectF(area.left(), band.top() + 100 * s, area.width(), 30 * s), Qt.AlignmentFlag.AlignCenter, self.sub)

        # 큰 글자 연출 (커지면서 나타났다 사라짐)
        age = t - self.toast_at
        if self.toast_text and age < self.toast_len:
            k = min(age / 0.18, 1.0)
            scale = 1.6 - 0.6 * (1 - (1 - k) ** 3)               # 1.6 -> 1.0 으로 '쾅'
            fade = 1.0 if age < self.toast_len - 0.35 else max(0.0, (self.toast_len - age) / 0.35)
            p.fillRect(area, _alpha(self.toast_color, 0.16 * fade))
            p.save()
            p.translate(area.center())
            p.scale(scale, scale)
            p.translate(-area.center())
            box = QRectF(area.left(), area.center().y() - 70 * s, area.width(), 120 * s)
            outlined_text(p, box, self.toast_text, _font(DISPLAY_FONT if self.toast_text.isascii() else KOREAN_FONT,
                                                         96 * s, italic=self.toast_text.isascii()),
                          _alpha(self.toast_color, fade), _alpha("#0B0E1C", fade), 12 * s)
            if self.toast_sub:
                outlined_text(p, QRectF(area.left(), box.bottom() + 4 * s, area.width(), 40 * s), self.toast_sub,
                              _font(KOREAN_FONT, 26 * s), _alpha("#FFFFFF", fade), _alpha("#0B0E1C", fade), 6 * s)
            p.restore()
