"""All painting. Inputs are theme + shape + state; the only IO is the cat
sprite sheet, read once and cached."""
import math

from island import theme
from PySide2.QtCore import QPointF, QRectF, Qt
from PySide2.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics,
                           QFontMetricsF, QImage,
                           QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap, QRadialGradient)

FAMILY_CACHE = {}

# The runner sprite sheet is RunCat Neo's five cat frames (Apache-2.0); the
# source PNGs are 56x36, so the slot is wider than it is tall.
PET_FRAMES = 5
PET_HEIGHT = 15.0
PET_WIDTH = PET_HEIGHT * 56.0 / 36.0
# RunCat scales speed linearly from 2 to 40 fps, which reads as stuck below
# 5% CPU and blurs into a streak at 100%. This keeps one gait cycle between
# 0.23 s and 0.83 s and bends the load axis so light load is already visible.
PET_IDLE_FPS = 6.0
PET_MAX_FPS = 22.0
PET_MIN_FPS = 4.0
PET_MOOD_RATE = {"awake": 1.0, "music": 1.2, "focus": 0.6, "happy": 1.4}
# 平滑时间常数：CPU 每 2 秒才采一次，不平滑会让速度一跳一跳。
PET_SMOOTH_TAU = 5.0
_CAT_CACHE = {}


def pet_fps(cpu, mood: str = "awake") -> float:
    """Frames per second for the runner, from idle jog to a capped sprint."""
    if cpu is None:
        return pet_idle_fps(mood)
    load = max(0.0, min(1.0, cpu))
    fps = PET_IDLE_FPS + (PET_MAX_FPS - PET_IDLE_FPS) * math.sqrt(load)
    return max(PET_MIN_FPS, min(PET_MAX_FPS,
                                fps * PET_MOOD_RATE.get(mood, 1.0)))


def pet_idle_fps(mood: str = "awake") -> float:
    """资源监控关闭、没有 CPU 读数时的速度：只按心情慢跑。"""
    return max(PET_MIN_FPS, min(PET_MAX_FPS,
                                PET_IDLE_FPS * PET_MOOD_RATE.get(mood, 1.0)))


def pet_smooth(previous, cpu, dt: float) -> float:
    """Exponential moving average, so a 2 s sample does not step the speed."""
    if cpu is None:
        return None
    if previous is None:
        return cpu
    alpha = 1.0 - math.exp(-max(0.0, dt) / PET_SMOOTH_TAU)
    return previous + (cpu - previous) * alpha


def ui_font(px: float, weight=QFont.Normal) -> QFont:
    family = FAMILY_CACHE.get("family")
    if family is None:
        families = QFontDatabase().families()
        for candidate in ("Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
                          "WenQuanYi Micro Hei", "Droid Sans Fallback", "DejaVu Sans"):
            if candidate in families:
                family = candidate
                break
        else:
            family = QFont().family()
        FAMILY_CACHE["family"] = family
    font = QFont(family)
    font.setPixelSize(max(1, int(round(px))))
    font.setWeight(weight)
    return font


def text_width(text: str, px: float, weight=QFont.Normal) -> int:
    return QFontMetrics(ui_font(px, weight)).horizontalAdvance(text)


def elide(text: str, px: float, width: float, weight=QFont.Normal) -> str:
    return QFontMetrics(ui_font(px, weight)).elidedText(text, Qt.ElideRight, int(width))


def wrap_text(text: str, px: float, width: float, weight=QFont.Normal):
    """Greedy character wrap; matches the reference project's break-anywhere."""
    if not text:
        return []
    metrics = QFontMetrics(ui_font(px, weight))
    rows = []
    line = ""
    for char in str(text):
        if char == "\n":
            rows.append(line)
            line = ""
            continue
        candidate = line + char
        if line and metrics.horizontalAdvance(candidate) > width:
            rows.append(line)
            line = char
        else:
            line = candidate
    if line:
        rows.append(line)
    return rows


def marquee_offset(text_width: float, room: float, elapsed: float,
                   speed: float = 24.0, gap: float = 24.0) -> float:
    if text_width <= room or room <= 0:
        return 0.0
    return (elapsed * speed) % (text_width + gap)


def seek_seconds(x: float, left: float, width: float, length: float) -> float:
    if width <= 0 or length <= 0:
        return 0.0
    return max(0.0, min(length, (x - left) / width * length))


def paint_marquee(painter: QPainter, rect: QRectF, text: str, theme, px: float,
                  elapsed: float, weight=QFont.Normal,
                  token: str = "textPrimary") -> None:
    width = text_width(text, px, weight)
    if width <= rect.width():
        paint_text(painter, rect, text, theme, px, weight, token=token)
        return
    offset = marquee_offset(width, rect.width(), elapsed)
    painter.save()
    painter.setClipRect(rect)
    painter.setPen(theme.color(token))
    painter.setFont(ui_font(px, weight))
    painter.drawText(QPointF(rect.left() - offset, rect.center().y() + px * 0.35), text)
    painter.drawText(QPointF(rect.left() - offset + width + 24, rect.center().y() + px * 0.35),
                     text)
    painter.restore()


def surface_path(shape) -> QPainterPath:
    r = shape.rect
    p = QPainterPath()
    if shape.style == "notch" and shape.shoulder > 0.5:
        s, c = shape.shoulder, shape.bottom_radius
        p.moveTo(r.left() - s, r.top())
        p.quadTo(r.left(), r.top(), r.left(), r.top() + s)
        p.lineTo(r.left(), r.bottom() - c)
        p.quadTo(r.left(), r.bottom(), r.left() + c, r.bottom())
        p.lineTo(r.right() - c, r.bottom())
        p.quadTo(r.right(), r.bottom(), r.right(), r.bottom() - c)
        p.lineTo(r.right(), r.top() + s)
        p.quadTo(r.right(), r.top(), r.right() + s, r.top())
        p.closeSubpath()
        return p
    top = min(shape.top_radius, r.height() / 2, r.width() / 2)
    bottom = min(shape.bottom_radius, r.height() / 2, r.width() / 2)
    p.moveTo(r.left() + top, r.top())
    p.lineTo(r.right() - top, r.top())
    p.quadTo(r.right(), r.top(), r.right(), r.top() + top)
    p.lineTo(r.right(), r.bottom() - bottom)
    p.quadTo(r.right(), r.bottom(), r.right() - bottom, r.bottom())
    p.lineTo(r.left() + bottom, r.bottom())
    p.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - bottom)
    p.lineTo(r.left(), r.top() + top)
    p.quadTo(r.left(), r.top(), r.left() + top, r.top())
    p.closeSubpath()
    return p


def paint_surface(painter: QPainter, path: QPainterPath, theme, accent=None) -> None:
    mat = theme.material
    kind = mat.get("kind", "opaque")
    rect = path.boundingRect()
    painter.save()
    if kind == "glass":
        tint = QColor(mat.get("tint", "#FFFFFF"))
        alpha = float(mat.get("alpha", 0.6))
        top = QColor(tint)
        top.setAlphaF(alpha * 0.72)
        bottom = QColor(tint)
        bottom.setAlphaF(alpha)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        gradient.setColorAt(0.0, top)
        gradient.setColorAt(1.0, bottom)
        painter.fillPath(path, gradient)
    elif kind == "fluid":
        base = QColor(mat.get("tint", "#1A1A1D"))
        base.setAlphaF(float(mat.get("alpha", 0.55)))
        painter.fillPath(path, base)
        glow = QRadialGradient(QPointF(rect.center().x() - rect.width() * 0.2, rect.center().y()),
                               max(rect.width(), 1) * 0.6)
        c = QColor(accent or theme.color("accent"))
        c.setAlphaF(float(mat.get("glow", 0.25)))
        glow.setColorAt(0.0, c)
        c.setAlphaF(0.0)
        glow.setColorAt(1.0, c)
        painter.fillPath(path, glow)
    else:
        painter.fillPath(path, theme.color("surface"))

    rim = QColor(255, 255, 255,
                 int(255 * float(mat.get("rim", 0.12)))
                 if kind != "opaque" else 10)
    painter.setPen(QPen(rim, 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(path)
    painter.restore()


BATTERY_W = 28.0
BATTERY_H = 13.0


def paint_battery(painter: QPainter, x: float, cy: float, level: float, theme,
                  charging: bool = False, scale: float = 1.0) -> float:
    """Gauge with the level inside it: no separate percent label."""
    w, h = BATTERY_W * scale, BATTERY_H * scale
    body = QRectF(x, cy - h / 2, w - 3.2 * scale, h)
    level = max(0.0, min(1.0, level))
    color = theme.color("success") if charging else (
        theme.color("danger") if level < 0.15 else theme.color("textPrimary"))
    outline = QColor(color)
    outline.setAlphaF(0.55)
    painter.setPen(QPen(outline, 1.1 * scale))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(body, 3.0 * scale, 3.0 * scale)
    painter.setPen(Qt.NoPen)
    painter.setBrush(outline)
    painter.drawRoundedRect(QRectF(body.right() + 1.0 * scale, cy - 2.6 * scale,
                                   2.2 * scale, 5.2 * scale), scale, scale)
    inner = body.adjusted(2.0 * scale, 2.0 * scale, -2.0 * scale, -2.0 * scale)
    soft = QColor(color)
    soft.setAlphaF(0.26)
    painter.setBrush(soft)
    painter.drawRoundedRect(QRectF(inner.left(), inner.top(),
                                   max(2.0 * scale, inner.width() * level),
                                   inner.height()), scale, scale)
    font = ui_font(8.5 * scale, QFont.DemiBold)
    text = str(int(round(level * 100)))
    metrics = QFontMetricsF(font)
    box = metrics.tightBoundingRect(text)
    painter.setPen(color)
    painter.setFont(font)
    painter.drawText(
        QPointF(body.center().x() - metrics.horizontalAdvance(text) / 2.0,
                cy - (box.top() + box.bottom()) / 2.0), text)
    return w


def mix_color(first: QColor, second: QColor, share: float) -> QColor:
    share = max(0.0, min(1.0, share))
    return QColor(
        round(first.red() + (second.red() - first.red()) * share),
        round(first.green() + (second.green() - first.green()) * share),
        round(first.blue() + (second.blue() - first.blue()) * share),
        round(first.alpha() + (second.alpha() - first.alpha()) * share),
    )


def ring_color(theme, level: float, normal_token: str = "accent") -> QColor:
    """BrimDeck's 80/92 levels, eased over a short band instead of jumping."""
    level = max(0.0, min(1.0, level))
    normal = theme.color(normal_token)
    warning = theme.color("warning")
    danger = theme.color("danger")
    if level >= 0.92:
        return danger
    if level >= 0.8:
        share = (level - 0.8) / 0.12
        return mix_color(warning, danger, share * share * (3.0 - 2.0 * share))
    if level >= 0.79:
        share = (level - 0.79) / 0.01
        return mix_color(normal, warning, share * share * (3.0 - 2.0 * share))
    return normal


def paint_ring_gauge(painter: QPainter, x: float, cy: float, size: float,
                     level: float, text: str, theme, token: str = "accent") -> float:
    """A percentage's ring, clockwise from the top, with its figure inside."""
    level = max(0.0, min(1.0, level))
    color = ring_color(theme, level, token)
    stroke = max(1.4, size * 0.11)
    rect = QRectF(x + stroke / 2, cy - size / 2 + stroke / 2,
                  size - stroke, size - stroke)
    painter.save()
    painter.setBrush(Qt.NoBrush)
    track = QPen(theme.color("ringTrack"), stroke)
    track.setCapStyle(Qt.RoundCap)
    painter.setPen(track)
    painter.drawEllipse(rect)
    if level > 0.002:
        pen = QPen(color, stroke)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        if level >= 0.999:
            painter.drawEllipse(rect)
        else:
            painter.drawArc(rect, 90 * 16, int(-360 * 16 * level))
    painter.setPen(color if level >= 0.8 else theme.color("textPrimary"))
    painter.setFont(ui_font(max(1.0, size * 0.35), QFont.DemiBold))
    painter.drawText(QRectF(x, cy - size / 2, size, size), Qt.AlignCenter, text)
    painter.restore()
    return size


def paint_quota_rings(painter: QPainter, x: float, cy: float, size: float,
                      shares, theme, tokens=None) -> None:
    """Two concentric remaining-share rings, as the reference quota pages."""
    shares = [max(0.0, min(1.0, float(value))) for value in (shares or [])][:2]
    tokens = list(tokens or [])
    count = max(1, len(shares))
    stroke = max(1.8, size * (0.075 if count > 1 else 0.11))
    gap = max(1.6, size * 0.045)
    painter.save()
    painter.setBrush(Qt.NoBrush)
    for index in range(count):
        radius = size / 2.0 - stroke / 2.0 - 1.0
        if index:
            radius -= index * (stroke + gap)
        rect = QRectF(x - radius, cy - radius, radius * 2, radius * 2)
        track = QPen(theme.color("ringTrack"), stroke)
        track.setCapStyle(Qt.RoundCap)
        painter.setPen(track)
        painter.drawEllipse(rect)
        if index >= len(shares):
            continue
        share = shares[index]
        if share <= 0.002:
            continue
        token = tokens[index] if index < len(tokens) else "accent"
        color = ring_color(theme, 1.0 - share, token)
        pen = QPen(color, stroke)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        if share >= 0.999:
            painter.drawEllipse(rect)
        else:
            painter.drawArc(rect, 90 * 16, int(-360 * 16 * share))
    text = "--" if not shares else f"{shares[0] * 100:.0f}%"
    color = (theme.color("textTertiary") if not shares else
             theme.color("textPrimary"))
    painter.setPen(color)
    painter.setFont(ui_font(max(8.0, size * (0.27 if count > 1 else 0.30)),
                            QFont.DemiBold))
    painter.drawText(QRectF(x - size / 2, cy - size / 2, size, size),
                     Qt.AlignCenter, text)
    painter.restore()


def paint_weather_icon(painter: QPainter, x: float, cy: float, size: float,
                       kind: str, theme) -> float:
    """The pill's tiny weather mark: one glyph-sized vector, no background."""
    s = size
    pen = max(1.0, s * 0.09)
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    if kind == "sun":
        c = QPointF(x + s / 2, cy)
        r = s * 0.2
        painter.setPen(QPen(theme.color("warning"), pen))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(c, r, r)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0),
                       (-0.7, -0.7), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7)):
            painter.drawLine(QPointF(c.x() + dx * r * 1.45, c.y() + dy * r * 1.45),
                             QPointF(c.x() + dx * r * 1.95, c.y() + dy * r * 1.95))
        painter.restore()
        return size

    if kind == "fog":
        painter.setPen(QPen(theme.color("textSecondary"), pen, Qt.SolidLine, Qt.RoundCap))
        for dy, left, right in ((-0.2, 0.18, 0.78), (0.05, 0.1, 0.88), (0.3, 0.22, 0.72)):
            painter.drawLine(QPointF(x + s * left, cy + s * dy),
                             QPointF(x + s * right, cy + s * dy))
        painter.restore()
        return size

    cloud = QPainterPath()
    cloud.addEllipse(QRectF(x + s * 0.12, cy - s * 0.19, s * 0.38, s * 0.34))
    cloud.addEllipse(QRectF(x + s * 0.34, cy - s * 0.31, s * 0.44, s * 0.44))
    cloud.addRoundedRect(QRectF(x + s * 0.14, cy - s * 0.02, s * 0.7, s * 0.3),
                         s * 0.13, s * 0.13)
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color("textSecondary"))
    painter.drawPath(cloud.simplified())

    if kind == "rain":
        painter.setPen(QPen(theme.color("accent"), pen, Qt.SolidLine, Qt.RoundCap))
        for dx in (0.35, 0.55, 0.75):
            painter.drawLine(QPointF(x + s * dx, cy + s * 0.35),
                             QPointF(x + s * (dx - 0.08), cy + s * 0.52))
    elif kind == "snow":
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("textPrimary"))
        for dx, dy in ((0.32, 0.43), (0.52, 0.5), (0.72, 0.41)):
            painter.drawEllipse(QPointF(x + s * dx, cy + s * dy), pen * 0.65, pen * 0.65)
    elif kind == "thunder":
        bolt = QPainterPath()
        bolt.moveTo(x + s * 0.53, cy + s * 0.26)
        bolt.lineTo(x + s * 0.4, cy + s * 0.58)
        bolt.lineTo(x + s * 0.54, cy + s * 0.56)
        bolt.lineTo(x + s * 0.48, cy + s * 0.8)
        bolt.lineTo(x + s * 0.73, cy + s * 0.42)
        bolt.lineTo(x + s * 0.58, cy + s * 0.44)
        bolt.closeSubpath()
        painter.setPen(Qt.NoPen)
        painter.setBrush(theme.color("warning"))
        painter.drawPath(bolt)
    painter.restore()
    return size


def paint_equalizer(painter: QPainter, x: float, cy: float, theme,
                    phase: float = 0.0, size: float = 1.0) -> float:
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color("equalizer"))
    for i, base in enumerate((5.0, 10.0, 7.0, 12.0)):
        import math
        h = max(2.0, base * (0.55 + 0.45 * abs(math.sin(phase + i * 0.9))))
        painter.drawRoundedRect(
            QRectF(x + i * 6 * size, cy + (6 - h) * size, 3 * size, h * size),
            1.5 * size, 1.5 * size)
    return 22.0 * size


def paint_play(painter: QPainter, x: float, cy: float, size: float, theme,
               token: str = "textPrimary") -> None:
    painter.save()
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color(token))
    path = QPainterPath()
    path.moveTo(x, cy - size / 2)
    path.lineTo(x + size * 0.85, cy)
    path.lineTo(x, cy + size / 2)
    path.closeSubpath()
    painter.drawPath(path)
    painter.restore()


def paint_pause(painter: QPainter, x: float, cy: float, size: float, theme,
                token: str = "textPrimary") -> None:
    painter.save()
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color(token))
    width = size * 0.28
    painter.drawRoundedRect(QRectF(x, cy - size / 2, width, size), 1, 1)
    painter.drawRoundedRect(QRectF(x + size - width, cy - size / 2, width, size), 1, 1)
    painter.restore()


def paint_skip(painter: QPainter, x: float, cy: float, size: float, theme,
               forward: bool = True) -> None:
    painter.save()
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color("textSecondary"))
    if not forward:
        painter.translate(x + size, 0)
        painter.scale(-1, 1)
        x = 0
    path = QPainterPath()
    path.moveTo(x, cy - size / 2)
    path.lineTo(x + size * 0.62, cy)
    path.lineTo(x, cy + size / 2)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawRoundedRect(QRectF(x + size * 0.66, cy - size / 2,
                                   size * 0.18, size), 1, 1)
    painter.restore()


def paint_panel(painter: QPainter, rect: QRectF, theme) -> None:
    painter.save()
    painter.setPen(QPen(theme.color("popupBorder"), 1))
    painter.setBrush(theme.color("popup"))
    painter.drawRoundedRect(rect, 14, 14)
    painter.restore()


def paint_text(painter: QPainter, rect: QRectF, text: str, theme, px: float,
               weight=QFont.Normal, align=Qt.AlignLeft | Qt.AlignVCenter,
               token: str = "textPrimary") -> None:
    painter.setPen(theme.color(token))
    painter.setFont(ui_font(px, weight))
    painter.drawText(rect, align, text)


def paint_button(painter: QPainter, rect: QRectF, text: str, theme,
                 active: bool = False, px: float = 9.5,
                 token: str = None) -> None:
    painter.save()
    painter.setPen(QPen(theme.color("outline"), 1) if not active else Qt.NoPen)
    painter.setBrush(theme.color("hover") if active else theme.color("fill"))
    painter.drawRoundedRect(rect, min(8.0, rect.height() / 2),
                            min(8.0, rect.height() / 2))
    painter.restore()
    metrics = QFontMetricsF(ui_font(px, QFont.DemiBold))
    box = metrics.tightBoundingRect(text)
    # AlignCenter 居中的是行盒，中文墨迹在行盒里偏下，按钮里看着就低 1px 左右
    drop = ((metrics.ascent() - metrics.descent()) + box.top() + box.bottom()) / 2.0
    paint_text(painter, rect.translated(0.0, -drop), text, theme, px,
               QFont.DemiBold, Qt.AlignCenter,
               token=token or ("accent" if active else "textSecondary"))


def paint_bar(painter: QPainter, rect: QRectF, ratio: float, theme,
              token: str = "accent") -> None:
    painter.save()
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color("track"))
    painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    ratio = max(0.0, min(1.0, ratio))
    if ratio > 0:
        painter.setBrush(theme.color(token))
        painter.drawRoundedRect(QRectF(rect.left(), rect.top(),
                                       rect.width() * ratio, rect.height()),
                                rect.height() / 2, rect.height() / 2)
    painter.restore()


AXIS_H = 11.0
REST_GAP_MINUTES = 10


def _minute_of(label):
    """`HHMM` -> minutes since midnight, or None when unreadable."""
    text = str(label or "").strip()
    if len(text) == 3:
        text = "0" + text
    if len(text) != 4 or not text.isdigit():
        return None
    hour, minute = int(text[:2]), int(text[2:])
    return hour * 60 + minute if hour < 24 and minute < 60 else None


def _clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def paint_trend(painter: QPainter, rect: QRectF, points, baseline: float,
                theme, token: str = "accent", up_token: str = "danger",
                down_token: str = "success") -> None:
    """分时图：昨收之上红、之下绿，昨收线实线画出，横坐标标时间和午休。

    昨收两侧的面积和线都按交点切开，所以跨过 0 线的那一段一半红一半绿。
    纵轴以昨收为中心对称，0 线正好在中间，涨跌幅度也好看。
    线按点序号铺开，午休两端直接连上，涨跌是连续的；那 90 分钟被压缩，
    所以靠整点刻度、午休处的虚线和底部的时刻文字把时间位置说明白。
    """
    values = []
    minutes = []
    for point in points or []:
        try:
            values.append(float(point[1]))
            minutes.append(_minute_of(point[0]))
        except (IndexError, TypeError, ValueError):
            continue
    try:
        base = float(baseline)
    except (TypeError, ValueError):
        base = 0.0
    if len(values) < 2 or rect.width() <= 2 or rect.height() <= AXIS_H + 2:
        return
    plot = QRectF(rect.left(), rect.top(), rect.width(),
                  rect.height() - AXIS_H)
    marks = values + ([base] if base else [])
    low, high = min(marks), max(marks)
    pad = (high - low) * 0.12 or max(abs(high) * 0.001, 0.01)
    low, high = low - pad, high + pad
    if base:
        reach = max(high - base, base - low)
        low, high = base - reach, base + reach
    last = len(values) - 1

    def x_at(index):
        return plot.left() + plot.width() * index / last

    def y_at(value):
        return plot.bottom() - plot.height() * (value - low) / (high - low)

    base_y = y_at(base) if base else 0.0
    up = theme.color(up_token) if base else theme.color(token)
    down = theme.color(down_token) if base else theme.color(token)
    flat = theme.color("textSecondary")

    def gradient(color):
        fill = QLinearGradient(0.0, plot.top(), 0.0, plot.bottom())
        top, bottom = QColor(color), QColor(color)
        top.setAlphaF(0.24)
        bottom.setAlphaF(0.02)
        fill.setColorAt(0.0, top)
        fill.setColorAt(1.0, bottom)
        return fill

    curve = QPainterPath(QPointF(x_at(0), y_at(values[0])))
    for index in range(1, len(values)):
        curve.lineTo(QPointF(x_at(index), y_at(values[index])))
    area = QPainterPath(curve)
    area.lineTo(QPointF(plot.right(), plot.bottom()))
    area.lineTo(QPointF(plot.left(), plot.bottom()))
    area.closeSubpath()

    def side(value):
        return 0 if not base else (value > base) - (value < base)

    def color_for(mark):
        if not base or mark > 0:
            return up
        return down if mark < 0 else flat

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    if base:
        bands = ((up, QRectF(plot.left(), plot.top(), plot.width(),
                             max(0.0, base_y - plot.top()))),
                 (down, QRectF(plot.left(), base_y, plot.width(),
                               max(0.0, plot.bottom() - base_y))))
        for color, box in bands:
            painter.save()
            clip = QPainterPath()
            clip.addRect(box)
            painter.setClipPath(clip)
            painter.setBrush(gradient(color))
            painter.drawPath(area)
            painter.restore()
    else:
        painter.setBrush(gradient(up))
        painter.drawPath(area)

    _paint_trend_axis(painter, rect, plot, minutes, x_at, theme)
    if base:
        painter.setPen(QPen(flat, 1.0))
        painter.drawLine(QPointF(plot.left(), base_y),
                         QPointF(plot.right(), base_y))

    sides = [side(value) for value in values]
    pen = QPen(up, 1.6)
    pen.setCapStyle(Qt.RoundCap)
    for index in range(last):
        first, second = sides[index], sides[index + 1]
        if first == 0:
            first = second
        start = QPointF(x_at(index), y_at(values[index]))
        end = QPointF(x_at(index + 1), y_at(values[index + 1]))
        pieces = [(first, start, end)]
        if first * second < 0:
            share = (base - values[index]) / (values[index + 1] - values[index])
            cross = QPointF(start.x() + (end.x() - start.x()) * share, base_y)
            pieces = [(first, start, cross), (second, cross, end)]
        for mark, begin, finish in pieces:
            pen.setColor(color_for(mark))
            painter.setPen(pen)
            painter.drawLine(begin, finish)

    painter.restore()


def _paint_trend_axis(painter, rect: QRectF, plot: QRectF, minutes, x_at,
                      theme) -> None:
    """底部的时间刻度：整点/半点竖线、午休虚线和首尾、整点、午休的时刻文字。"""
    known = [(index, minute) for index, minute in enumerate(minutes)
             if minute is not None]
    if len(known) < 2:
        return
    first_x, last_x = x_at(known[0][0]), x_at(known[-1][0])
    rest_x = 0.0
    widest = REST_GAP_MINUTES
    for (index, minute), (nxt, later) in zip(known, known[1:]):
        if later - minute > widest and nxt - index <= 2:
            widest, rest_x = later - minute, (x_at(index) + x_at(nxt)) / 2.0

    ticks = []
    for index, minute in known:
        if minute % 30:
            continue
        x = x_at(index)
        if x <= first_x + 1 or x >= last_x - 1:
            continue
        if rest_x and abs(x - rest_x) < 26.0:
            continue
        if ticks and x - ticks[-1][0] < 20.0:
            continue
        ticks.append((x, minute))
    pen = QPen(theme.color("hairline"), 1.0)
    painter.setPen(pen)
    for x, _ in ticks:
        painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
    if rest_x:
        # 午休两端是连着的，虚线只说明这段时间被压缩、对应哪一刻
        painter.setPen(QPen(theme.color("textTertiary"), 1.0, Qt.DashLine))
        painter.drawLine(QPointF(rest_x, plot.top()),
                         QPointF(rest_x, plot.bottom()))

    labels = [(first_x, _clock(known[0][1]), Qt.AlignLeft),
              (last_x, _clock(known[-1][1]), Qt.AlignRight)]
    for x, minute in ticks:
        if minute % 60 == 0:
            labels.append((x, _clock(minute), Qt.AlignHCenter))
    if rest_x:
        labels.append((rest_x, "午休", Qt.AlignHCenter))
    labels.sort(key=lambda item: item[0])
    top = rect.bottom() - AXIS_H + 1.0
    box_h = AXIS_H - 1.0
    kept_right = None
    for x, text, align in labels:
        half = text_width(text, 7.5) / 2.0 + 3.0
        if align == Qt.AlignLeft:
            left = plot.left()
        elif align == Qt.AlignRight:
            left = plot.right() - 2.0 * half
        else:
            left = x - half
        if kept_right is not None and left < kept_right:
            continue
        paint_text(painter, QRectF(left, top, 2.0 * half, box_h), text, theme,
                   7.5, align=align | Qt.AlignVCenter, token="textTertiary")
        kept_right = left + 2.0 * half


def paint_pet(painter: QPainter, x: float, cy: float, size: float, theme,
              mood: str = "awake", phase: float = 0.0) -> None:
    """The island's runner: five RunCat frames, tinted to the theme ink.

    Frames are decoded and tinted once per (color, height) and cached, so a
    running cat costs one blit. `size` stays the slot height; the sprite is
    PET_WIDTH / PET_HEIGHT wider than it is tall. `phase` is the caller's
    accumulated frame count, so a changing `pet_fps` never rewinds the cat.
    """
    frames = cat_frames(theme, size)
    if not frames:
        return
    frame = frames[int(phase) % len(frames)]
    painter.drawPixmap(int(round(x)), int(round(cy - frame.height() / 2.0)),
                       frame)


def cat_frames(theme, height: float):
    """Tinted cat pixmaps for one slot height, or () when the assets are gone."""
    height = max(1, int(round(height)))
    ink = theme.color("textPrimary")
    key = (ink.name(), height)
    frames = _CAT_CACHE.get(key)
    if frames is None:
        frames = _load_cat_frames(ink, height)
        # shortcut: cache is keyed by rounded height, so a continuous scale
        # slider would grow it; 24 covers every theme x scale we ship.
        if len(_CAT_CACHE) > 24:
            _CAT_CACHE.clear()
        _CAT_CACHE[key] = frames
    return frames


def _load_cat_frames(ink, height: int):
    source = theme.resource_dir() / "assets" / "cat"
    frames = []
    for index in range(PET_FRAMES):
        image = QImage(str(source / f"cat-frame-{index}.png"))
        if image.isNull():
            return ()
        width = max(1, int(round(height * image.width() / image.height())))
        image = image.scaled(width, height, Qt.KeepAspectRatio,
                             Qt.SmoothTransformation)
        tinted = QImage(image.size(), QImage.Format_ARGB32)
        tinted.fill(QColor(0, 0, 0, 0))
        painter = QPainter(tinted)
        painter.drawImage(tinted.rect(), image, image.rect())
        painter.setCompositionMode(QPainter.CompositionMode_SourceIn)
        painter.fillRect(tinted.rect(), ink)
        painter.end()
        frames.append(QPixmap.fromImage(tinted))
    return frames


def paint_chevron(painter: QPainter, x: float, cy: float, direction: float,
                  theme, alpha: float = 1.0) -> None:
    color = theme.color("textSecondary")
    color.setAlphaF(max(0.0, min(1.0, alpha)))
    painter.save()
    painter.setPen(QPen(color, 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawLine(QPointF(x, cy - 5), QPointF(x + 5 * direction, cy))
    painter.drawLine(QPointF(x + 5 * direction, cy), QPointF(x, cy + 5))
    painter.restore()


def paint_gear(painter: QPainter, cx: float, cy: float, size: float, theme) -> None:
    import math
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(QPen(theme.color("textSecondary"), max(1.1, size * 0.12),
                        Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawEllipse(QPointF(cx, cy), size * 0.33, size * 0.33)
    for index in range(6):
        angle = math.tau * index / 6
        inner = size * 0.38
        outer = size * 0.48
        painter.drawLine(QPointF(cx + math.cos(angle) * inner,
                                 cy + math.sin(angle) * inner),
                         QPointF(cx + math.cos(angle) * outer,
                                 cy + math.sin(angle) * outer))
    painter.drawEllipse(QPointF(cx, cy), size * 0.09, size * 0.09)
    painter.restore()


def paint_checklist(painter: QPainter, x: float, cy: float, size: float, theme,
                    token: str = "success") -> None:
    painter.save()
    color = theme.color(token)
    painter.setPen(QPen(color, max(1.0, size * 0.11), Qt.SolidLine, Qt.RoundCap))
    for row in (-1, 1):
        y = cy + row * size * 0.24
        box = QRectF(x, y - size * 0.14, size * 0.28, size * 0.28)
        painter.drawRoundedRect(box, size * 0.05, size * 0.05)
        painter.drawLine(QPointF(box.left() + size * 0.07, box.center().y()),
                         QPointF(box.left() + size * 0.13, box.bottom() - size * 0.05))
        painter.drawLine(QPointF(box.left() + size * 0.13, box.bottom() - size * 0.05),
                         QPointF(box.right() - size * 0.04, box.top() + size * 0.05))
        painter.drawLine(QPointF(x + size * 0.42, y),
                         QPointF(x + size * 0.92, y))
    painter.restore()


def paint_envelope(painter: QPainter, x: float, cy: float, size: float, theme,
                   token: str = "accent") -> None:
    painter.save()
    color = theme.color(token)
    painter.setPen(QPen(color, max(1.0, size * 0.1), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    body = QRectF(x, cy - size * 0.32, size, size * 0.64)
    painter.drawRoundedRect(body, size * 0.08, size * 0.08)
    flap = QPainterPath()
    flap.moveTo(body.left(), body.top() + size * 0.08)
    flap.lineTo(body.center().x(), body.center().y() + size * 0.04)
    flap.lineTo(body.right(), body.top() + size * 0.08)
    painter.drawPath(flap)
    painter.restore()


def paint_tomato(painter: QPainter, cx: float, cy: float, size: float, theme,
                 token: str = "danger") -> None:
    painter.save()
    color = theme.color(token)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(cx, cy + size * 0.09), size * 0.42,
                        size * 0.35)
    highlight = QColor(255, 255, 255, 60)
    painter.setBrush(highlight)
    painter.drawEllipse(QPointF(cx - size * 0.12, cy - size * 0.02),
                        size * 0.1, size * 0.06)
    leaf = theme.color("success")
    painter.setBrush(leaf)
    for direction in (-1, 1):
        leaf_path = QPainterPath()
        leaf_path.moveTo(cx, cy - size * 0.26)
        leaf_path.quadTo(cx + direction * size * 0.36, cy - size * 0.4,
                         cx + direction * size * 0.32, cy - size * 0.18)
        leaf_path.quadTo(cx + direction * size * 0.16, cy - size * 0.16,
                         cx, cy - size * 0.26)
        painter.drawPath(leaf_path)
    painter.setPen(QPen(leaf, max(1.0, size * 0.08), Qt.SolidLine,
                        Qt.RoundCap))
    painter.drawLine(QPointF(cx, cy - size * 0.26),
                     QPointF(cx, cy - size * 0.43))
    painter.restore()


def paint_file(painter: QPainter, cx: float, cy: float, size: float, theme,
               token: str = "textSecondary") -> None:
    painter.save()
    color = theme.color(token)
    painter.setPen(QPen(color, max(1.1, size * 0.075), Qt.SolidLine,
                        Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    width, height, fold = size * 0.62, size * 0.8, size * 0.2
    left, top = cx - width / 2, cy - height / 2
    path = QPainterPath()
    path.moveTo(left, top)
    path.lineTo(left + width - fold, top)
    path.lineTo(left + width, top + fold)
    path.lineTo(left + width, top + height)
    path.lineTo(left, top + height)
    path.closeSubpath()
    painter.drawPath(path)
    painter.drawLine(QPointF(left + width - fold, top),
                     QPointF(left + width - fold, top + fold))
    painter.drawLine(QPointF(left + width - fold, top + fold),
                     QPointF(left + width, top + fold))
    painter.drawLine(QPointF(left + width * 0.22, top + height * 0.62),
                     QPointF(left + width * 0.78, top + height * 0.62))
    painter.drawLine(QPointF(left + width * 0.22, top + height * 0.78),
                     QPointF(left + width * 0.62, top + height * 0.78))
    painter.restore()


def paint_drop(painter: QPainter, cx: float, cy: float, size: float, theme,
               token: str = "accent") -> None:
    painter.save()
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color(token))
    drop = QPainterPath()
    drop.moveTo(cx, cy - size * 0.5)
    drop.cubicTo(cx + size * 0.42, cy - size * 0.06,
                 cx + size * 0.38, cy + size * 0.38, cx, cy + size * 0.38)
    drop.cubicTo(cx - size * 0.38, cy + size * 0.38,
                 cx - size * 0.42, cy - size * 0.06, cx, cy - size * 0.5)
    painter.drawPath(drop)
    painter.restore()


def paint_spark(painter: QPainter, cx: float, cy: float, size: float, theme,
                token: str = "accent") -> None:
    """A small four-point spark, the AI activity mark."""
    path = QPainterPath()
    outer, inner = size * 0.48, size * 0.26
    for index in range(8):
        angle = -math.pi / 2 + index * math.pi / 4
        radius = outer if index % 2 == 0 else inner
        point = QPointF(cx + radius * math.cos(angle),
                        cy + radius * math.sin(angle))
        if index == 0:
            path.moveTo(point)
        else:
            path.lineTo(point)
    path.closeSubpath()
    painter.save()
    painter.setPen(Qt.NoPen)
    painter.setBrush(theme.color(token))
    painter.drawPath(path)
    painter.restore()


def paint_tray(painter: QPainter, cx: float, cy: float, size: float, theme) -> None:
    painter.save()
    painter.setPen(QPen(theme.color("textTertiary"), max(1.2, size * 0.07),
                        Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    tray = QPainterPath()
    tray.moveTo(cx - size * 0.42, cy - size * 0.24)
    tray.lineTo(cx - size * 0.2, cy - size * 0.24)
    tray.lineTo(cx - size * 0.1, cy - size * 0.1)
    tray.lineTo(cx + size * 0.42, cy - size * 0.1)
    tray.lineTo(cx + size * 0.32, cy + size * 0.28)
    tray.lineTo(cx - size * 0.32, cy + size * 0.28)
    tray.closeSubpath()
    painter.drawPath(tray)
    painter.restore()


def paint_plus(painter: QPainter, cx: float, cy: float, size: float, theme,
               token: str = "textSecondary") -> None:
    painter.save()
    painter.setPen(QPen(theme.color(token), max(1.2, size * 0.12),
                        Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(cx - size / 2, cy), QPointF(cx + size / 2, cy))
    painter.drawLine(QPointF(cx, cy - size / 2), QPointF(cx, cy + size / 2))
    painter.restore()


def paint_close(painter: QPainter, cx: float, cy: float, size: float, theme,
                token: str = "textTertiary") -> None:
    painter.save()
    painter.setPen(QPen(theme.color(token), max(1.0, size * 0.12),
                        Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(cx - size / 2, cy - size / 2),
                     QPointF(cx + size / 2, cy + size / 2))
    painter.drawLine(QPointF(cx + size / 2, cy - size / 2),
                     QPointF(cx - size / 2, cy + size / 2))
    painter.restore()


def paint_dot(painter: QPainter, cx: float, cy: float, radius: float, theme,
              token: str = "danger", ring_token: str = "surface") -> None:
    """提醒小圆点，描边保证在任何底色上都分得出来。"""
    painter.save()
    painter.setBrush(theme.color(token))
    painter.setPen(QPen(theme.color(ring_token), 1))
    painter.drawEllipse(QPointF(cx, cy), radius, radius)
    painter.restore()


def paint_pencil(painter: QPainter, cx: float, cy: float, size: float, theme,
                 token: str = "textSecondary") -> None:
    painter.save()
    painter.setPen(QPen(theme.color(token), max(1.0, size * 0.1),
                        Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawLine(QPointF(cx - size * 0.42, cy + size * 0.42),
                     QPointF(cx + size * 0.3, cy - size * 0.36))
    painter.drawLine(QPointF(cx - size * 0.42, cy + size * 0.42),
                     QPointF(cx - size * 0.24, cy + size * 0.48))
    painter.drawLine(QPointF(cx + size * 0.3, cy - size * 0.36),
                     QPointF(cx + size * 0.42, cy - size * 0.3))
    painter.drawLine(QPointF(cx + size * 0.28, cy - size * 0.26),
                     QPointF(cx - size * 0.2, cy + size * 0.26))
    painter.restore()


def paint_pin(painter: QPainter, cx: float, cy: float, size: float, theme,
              token: str = "accent") -> None:
    painter.save()
    color = theme.color(token)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(cx, cy - size * 0.3), size * 0.2, size * 0.16)
    body = QPainterPath()
    body.moveTo(cx - size * 0.24, cy - size * 0.14)
    body.lineTo(cx + size * 0.24, cy - size * 0.14)
    body.lineTo(cx + size * 0.1, cy + size * 0.2)
    body.lineTo(cx - size * 0.1, cy + size * 0.2)
    body.closeSubpath()
    painter.drawPath(body)
    painter.setPen(QPen(color, max(1.0, size * 0.1), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(cx, cy + size * 0.18),
                     QPointF(cx, cy + size * 0.46))
    painter.restore()


def paint_clipboard(painter: QPainter, cx: float, cy: float, size: float, theme,
                    token: str = "textTertiary") -> None:
    painter.save()
    color = theme.color(token)
    painter.setPen(QPen(color, max(1.0, size * 0.08), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    body = QRectF(cx - size * 0.34, cy - size * 0.4, size * 0.68, size * 0.8)
    painter.drawRoundedRect(body, size * 0.1, size * 0.1)
    clip = QRectF(cx - size * 0.16, cy - size * 0.48, size * 0.32, size * 0.18)
    painter.drawRoundedRect(clip, size * 0.05, size * 0.05)
    painter.restore()


def paint_thumbnail(painter: QPainter, rect: QRectF, pixmap, theme,
                    radius: float = 3.0, fallback=None) -> bool:
    """圆角裁切地铺满 pixmap；没有可用图时调用 fallback 画占位图标。

    pixmap 由调用方负责读盘和缓存，这里只做绘制，保持 render 无 IO。
    """
    if pixmap is None or pixmap.isNull():
        if fallback is not None:
            fallback()
        return False
    painter.save()
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    painter.setClipPath(path)
    size = rect.size().toSize()
    scaled = pixmap.scaled(size, Qt.KeepAspectRatioByExpanding,
                           Qt.SmoothTransformation)
    left = rect.left() + (size.width() - scaled.width()) / 2.0
    top = rect.top() + (size.height() - scaled.height()) / 2.0
    painter.drawPixmap(QRectF(left, top, scaled.width(), scaled.height()).toRect(),
                       scaled)
    painter.restore()
    painter.save()
    painter.setPen(QPen(theme.color("hairline"), 1))
    painter.setBrush(Qt.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()
    return True


def paint_picture(painter: QPainter, cx: float, cy: float, size: float, theme,
                  token: str = "textTertiary") -> None:
    """图片占位符：相框加一座小山，缩略图读不出来时用。"""
    painter.save()
    color = theme.color(token)
    painter.setPen(QPen(color, max(1.0, size * 0.09), Qt.SolidLine, Qt.RoundCap,
                        Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    frame = QRectF(cx - size * 0.42, cy - size * 0.34, size * 0.84, size * 0.68)
    painter.drawRoundedRect(frame, size * 0.1, size * 0.1)
    path = QPainterPath()
    path.moveTo(frame.left() + size * 0.08, frame.bottom() - size * 0.1)
    path.lineTo(frame.left() + size * 0.3, cy + size * 0.02)
    path.lineTo(frame.left() + size * 0.46, frame.bottom() - size * 0.1)
    painter.drawPath(path)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawEllipse(QPointF(frame.right() - size * 0.2, cy - size * 0.12),
                        size * 0.07, size * 0.07)
    painter.restore()


def paint_bell(painter: QPainter, cx: float, cy: float, size: float, theme,
               token: str = "textPrimary") -> None:
    painter.save()
    color = theme.color(token)
    painter.setPen(QPen(color, max(1.0, size * 0.1), Qt.SolidLine, Qt.RoundCap,
                        Qt.RoundJoin))
    painter.setBrush(Qt.NoBrush)
    bell = QPainterPath()
    bell.moveTo(cx - size * 0.34, cy + size * 0.18)
    bell.quadTo(cx - size * 0.22, cy + size * 0.02, cx - size * 0.22, cy - size * 0.14)
    bell.quadTo(cx - size * 0.2, cy - size * 0.38, cx, cy - size * 0.38)
    bell.quadTo(cx + size * 0.2, cy - size * 0.38, cx + size * 0.22, cy - size * 0.14)
    bell.quadTo(cx + size * 0.22, cy + size * 0.02, cx + size * 0.34, cy + size * 0.18)
    bell.closeSubpath()
    painter.drawPath(bell)
    painter.drawLine(QPointF(cx, cy - size * 0.45), QPointF(cx, cy - size * 0.38))
    painter.drawLine(QPointF(cx - size * 0.08, cy + size * 0.3),
                     QPointF(cx + size * 0.08, cy + size * 0.3))
    painter.restore()
