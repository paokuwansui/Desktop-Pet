"""Custom-painted widgets used by the desktop pet and companion panel."""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtProperty,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QMessageBox,
    QWidget,
)

from .theme import (
    ACCENT,
    ACCENT_2,
    ACCENT_SOFT,
    GOLD,
    MUTED,
    TEXT,
    make_font,
    mix_color,
    qcolor,
)


def card(variant: str = "card") -> QFrame:
    frame = QFrame()
    frame.setProperty("variant", variant)
    return frame


def rounded_path(rect: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def star_path(cx: float, cy: float, outer: float, inner: float, points: int = 4) -> QPainterPath:
    path = QPainterPath()
    for index in range(points * 2):
        radius = outer if index % 2 == 0 else inner
        angle = -math.pi / 2 + index * math.pi / points
        point = QPointF(cx + math.cos(angle) * radius, cy + math.sin(angle) * radius)
        if index == 0:
            path.moveTo(point)
        else:
            path.lineTo(point)
    path.closeSubpath()
    return path


def square_avatar_pixmap(pixmap: QPixmap, size: int) -> QPixmap:
    """Crop a portrait-friendly square thumbnail for window and tray icons."""

    if pixmap.isNull() or size <= 0:
        return QPixmap()
    target = QSize(size * 2, size * 2)
    scaled = pixmap.scaled(
        target,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    extra_y = max(0, scaled.height() - target.height())
    source_y = extra_y * 0.05 if pixmap.height() > pixmap.width() * 1.2 else extra_y / 2
    source = QRect(
        (scaled.width() - target.width()) // 2,
        int(source_y),
        target.width(),
        target.height(),
    )
    return scaled.copy(source).scaled(
        size,
        size,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def heart_path(cx: float, cy: float, size: float) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(cx, cy + size * 0.42)
    path.cubicTo(
        cx - size * 0.86,
        cy - size * 0.08,
        cx - size * 0.54,
        cy - size * 0.92,
        cx,
        cy - size * 0.38,
    )
    path.cubicTo(
        cx + size * 0.54,
        cy - size * 0.92,
        cx + size * 0.86,
        cy - size * 0.08,
        cx,
        cy + size * 0.42,
    )
    path.closeSubpath()
    return path


def confirm(
    parent: QWidget | None,
    title: str,
    text: str,
    *,
    confirm_text: str,
    destructive: bool = False,
) -> bool:
    """Ask a yes/no question with readable Chinese buttons."""

    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Question)
    confirm_button = box.addButton(confirm_text, QMessageBox.ButtonRole.AcceptRole)
    confirm_button.setProperty("variant", "danger" if destructive else "primary")
    if destructive:
        confirm_button.setStyleSheet(
            "QPushButton {"
            " color: #FFE1E6;"
            " background-color: rgba(255, 112, 131, 52%);"
            " border: 1px solid rgba(255, 140, 155, 65%);"
            "}"
            "QPushButton:hover {"
            " background-color: rgba(255, 112, 131, 72%);"
            "}"
        )
    cancel_button = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel_button)
    box.exec()
    return box.clickedButton() is confirm_button


def alert(
    parent: QWidget | None,
    title: str,
    text: str,
    *,
    critical: bool = False,
) -> None:
    """Show an informational or error dialog with a Chinese button."""

    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Critical if critical else QMessageBox.Icon.Information)
    box.addButton("知道了", QMessageBox.ButtonRole.AcceptRole)
    box.exec()


class AmbientPanel(QFrame):
    """Glass panel with soft aurora orbs, stars and a gradient border."""

    _STARS = (
        (0.08, 0.11, 1.0, 110),
        (0.19, 0.07, 0.7, 65),
        (0.37, 0.16, 0.9, 75),
        (0.67, 0.08, 0.8, 65),
        (0.86, 0.15, 1.1, 95),
        (0.93, 0.31, 0.6, 70),
        (0.12, 0.62, 0.8, 55),
        (0.24, 0.88, 0.7, 70),
        (0.51, 0.93, 0.6, 60),
        (0.77, 0.84, 0.9, 75),
        (0.92, 0.72, 0.65, 65),
    )

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._daylight = 0.0

    def set_daylight(self, value: float) -> None:
        """Blend the panel between its deep-night and brighter-day palettes."""

        value = max(0.0, min(1.0, float(value)))
        if abs(value - self._daylight) > 0.0015:
            self._daylight = value
            self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.8, 0.8, -0.8, -0.8)
        path = rounded_path(rect, 28)
        painter.setClipPath(path)

        daylight = self._daylight
        background = QLinearGradient(rect.topLeft(), rect.bottomRight())
        background.setColorAt(0.0, mix_color("#0C0913", "#352A45", daylight))
        background.setColorAt(0.52, mix_color("#130D1B", "#47375A", daylight))
        background.setColorAt(1.0, mix_color("#1B1226", "#5C4774", daylight))
        painter.fillPath(path, background)

        orb = QRadialGradient(QPointF(rect.left() + rect.width() * 0.08, rect.top() + rect.height() * 0.12), rect.width() * 0.8)
        orb.setColorAt(0.0, qcolor(ACCENT, round(62 + 30 * daylight)))
        orb.setColorAt(0.35, qcolor(ACCENT, round(24 + 18 * daylight)))
        orb.setColorAt(1.0, qcolor(ACCENT, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(orb))
        painter.drawRect(rect)

        orb2 = QRadialGradient(QPointF(rect.right() - rect.width() * 0.03, rect.bottom() - rect.height() * 0.02), rect.width() * 0.85)
        orb2.setColorAt(0.0, qcolor(ACCENT_2, round(64 + 30 * daylight)))
        orb2.setColorAt(0.42, qcolor(ACCENT_2, round(22 + 16 * daylight)))
        orb2.setColorAt(1.0, qcolor(ACCENT_2, 0))
        painter.setBrush(QBrush(orb2))
        painter.drawRect(rect)

        for fx, fy, size, alpha in self._STARS:
            cx = rect.left() + rect.width() * fx
            cy = rect.top() + rect.height() * fy
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor("#FFFFFF", round(alpha * (1.0 - 0.6 * daylight))))
            painter.drawPath(star_path(cx, cy, size * 2.0, size * 0.62))

        painter.setClipping(False)
        border = QLinearGradient(rect.topLeft(), rect.bottomRight())
        border.setColorAt(0.0, qcolor("#FFFFFF", round(42 + 20 * daylight)))
        border.setColorAt(0.4, qcolor(ACCENT, round(50 + 22 * daylight)))
        border.setColorAt(1.0, qcolor(ACCENT_2, round(38 + 22 * daylight)))
        painter.setPen(QPen(QBrush(border), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)


class AvatarWidget(QWidget):
    """Circular character portrait with a soft accent ring."""

    def __init__(self, size: int = 54, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._pixmap = QPixmap()
        self._accent = QColor(ACCENT)

    def set_avatar(self, pixmap: QPixmap, accent: str | None = None) -> None:
        self._pixmap = QPixmap(pixmap)
        if accent:
            self._accent = QColor(accent)
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)

        circle = QPainterPath()
        circle.addEllipse(rect)
        background = QLinearGradient(rect.topLeft(), rect.bottomRight())
        background.setColorAt(0.0, qcolor(self._accent.name(), 100))
        background.setColorAt(1.0, qcolor(ACCENT_2, 86))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(background))
        painter.drawPath(circle)

        if not self._pixmap.isNull():
            painter.save()
            painter.setClipPath(circle)
            target = QSize(self.width() * 2, self.height() * 2)
            scaled = self._pixmap.scaled(
                target,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            extra_y = max(0, scaled.height() - target.height())
            if self._pixmap.height() > self._pixmap.width() * 1.2:
                # Portrait action images are usually full-body; keep the head
                # area in the circle instead of centering on the torso.
                source_y = extra_y * 0.05
            else:
                source_y = extra_y / 2
            source_rect = QRectF(
                (scaled.width() - target.width()) / 2,
                source_y,
                target.width(),
                target.height(),
            )
            painter.drawPixmap(rect, scaled, source_rect)
            painter.restore()

        ring = QLinearGradient(rect.topLeft(), rect.bottomRight())
        ring.setColorAt(0.0, qcolor("#FFFFFF", 170))
        ring.setColorAt(0.55, qcolor(self._accent.name(), 210))
        ring.setColorAt(1.0, qcolor(ACCENT_2, 150))
        painter.setPen(QPen(QBrush(ring), 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(circle)


class RingProgress(QWidget):
    """Circular progress ring with a large central value."""

    def __init__(self, size: int = 220, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._progress = 0.0
        self._main_text = "00:00"
        self._sub_text = ""
        self._start_color = QColor(ACCENT)
        self._end_color = QColor(ACCENT_2)

    def set_data(
        self,
        progress: float,
        main_text: str,
        sub_text: str,
        start_color: QColor | str,
        end_color: QColor | str,
    ) -> None:
        progress = min(1.0, max(0.0, float(progress)))
        start_color = QColor(start_color) if isinstance(start_color, str) else start_color
        end_color = QColor(end_color) if isinstance(end_color, str) else end_color
        changed = (
            abs(progress - self._progress) > 1e-5
            or main_text != self._main_text
            or sub_text != self._sub_text
            or start_color != self._start_color
            or end_color != self._end_color
        )
        if changed:
            self._progress = progress
            self._main_text = main_text
            self._sub_text = sub_text
            self._start_color = start_color
            self._end_color = end_color
            self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width = self.width()
        height = self.height()
        center = QPointF(width / 2, height / 2)
        radius = min(width, height) / 2 - 18
        rect = QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)

        halo = QRadialGradient(center, radius * 1.28)
        halo.setColorAt(0.0, qcolor(self._start_color.name(), 26))
        halo.setColorAt(0.62, qcolor(self._end_color.name(), 11))
        halo.setColorAt(1.0, qcolor(self._end_color.name(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(center, radius * 1.28, radius * 1.28)

        track_pen = QPen(qcolor("#FFFFFF", 24), 12)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(rect, 90 * 16, -360 * 16)

        if self._progress > 0:
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0.0, self._start_color)
            gradient.setColorAt(1.0, self._end_color)

            glow_pen = QPen(qcolor(self._start_color.name(), 45), 20)
            glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(glow_pen)
            painter.drawArc(rect, 90 * 16, int(-self._progress * 360 * 16))

            progress_pen = QPen(QBrush(gradient), 12)
            progress_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(progress_pen)
            painter.drawArc(rect, 90 * 16, int(-self._progress * 360 * 16))

            angle = math.radians(90 - self._progress * 360)
            dot = QPointF(
                center.x() + radius * math.cos(angle),
                center.y() - radius * math.sin(angle),
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(qcolor(self._start_color.name(), 70))
            painter.drawEllipse(dot, 8, 8)
            painter.setBrush(QColor("#FFF9FD"))
            painter.drawEllipse(dot, 4.2, 4.2)

        main_font = make_font(max(26, int(radius * 0.54)), QFont.Weight.Bold, letter_spacing=0.5)
        sub_font = make_font(12, QFont.Weight.Medium)
        main_metrics = QFontMetrics(main_font)
        sub_metrics = QFontMetrics(sub_font)
        block_height = main_metrics.height() + 3 + sub_metrics.height()
        block_top = center.y() - block_height / 2

        painter.setFont(main_font)
        painter.setPen(QColor(TEXT))
        painter.drawText(
            QRectF(center.x() - radius, block_top, radius * 2, main_metrics.height()),
            int(Qt.AlignmentFlag.AlignCenter),
            self._main_text,
        )

        painter.setFont(sub_font)
        painter.setPen(qcolor(MUTED, 235))
        painter.drawText(
            QRectF(
                center.x() - radius,
                block_top + main_metrics.height() + 3,
                radius * 2,
                sub_metrics.height(),
            ),
            int(Qt.AlignmentFlag.AlignCenter),
            self._sub_text,
        )


class MeterBar(QWidget):
    """Compact label + value + gradient progress bar for pet vitals."""

    def __init__(
        self,
        title: str,
        icon_kind: str,
        start_color: QColor | str,
        end_color: QColor | str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedHeight(36)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._title = title
        self._icon_kind = icon_kind
        self._start_color = QColor(start_color)
        self._end_color = QColor(end_color)
        self._progress = 0.0
        self._value_text = "0"

    def set_state(self, progress: float, value_text: str) -> None:
        progress = max(0.0, min(1.0, float(progress)))
        if (
            abs(progress - self._progress) > 1e-4
            or value_text != self._value_text
        ):
            self._progress = progress
            self._value_text = value_text
            self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        width = self.width()

        title_font = make_font(11, QFont.Weight.Medium)
        value_font = make_font(11, QFont.Weight.DemiBold)
        value_metrics = QFontMetrics(value_font)

        painter.setPen(Qt.PenStyle.NoPen)
        if self._icon_kind == "food":
            bowl = QPainterPath()
            bowl.moveTo(2.2, 8.5)
            bowl.lineTo(11.8, 8.5)
            bowl.cubicTo(11.4, 13.3, 9.4, 15.0, 7.0, 15.0)
            bowl.cubicTo(4.6, 15.0, 2.6, 13.3, 2.2, 8.5)
            bowl.closeSubpath()
            painter.setBrush(self._start_color)
            painter.drawPath(bowl)
            painter.setPen(QPen(self._start_color, 1.3, cap=Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(5.2, 5.7), QPointF(5.0, 3.2))
            painter.drawLine(QPointF(8.8, 5.7), QPointF(9.0, 3.2))
        else:
            painter.setBrush(self._start_color)
            painter.drawPath(heart_path(7.0, 9.8, 8.8))

        painter.setFont(title_font)
        painter.setPen(qcolor(MUTED))
        painter.drawText(
            QRectF(17, 0, width - 17 - value_metrics.horizontalAdvance(self._value_text) - 4, 20),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._title,
        )

        painter.setFont(value_font)
        painter.setPen(self._start_color)
        painter.drawText(
            QRectF(0, 0, width, 20),
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
            self._value_text,
        )

        track_rect = QRectF(0, self.height() - 9, width, 5.5)
        track = rounded_path(track_rect, track_rect.height() / 2)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor("#FFFFFF", 24))
        painter.drawPath(track)

        if self._progress > 0:
            fill_rect = QRectF(
                track_rect.left(),
                track_rect.top(),
                max(track_rect.height(), track_rect.width() * self._progress),
                track_rect.height(),
            )
            fill = rounded_path(fill_rect, track_rect.height() / 2)
            gradient = QLinearGradient(fill_rect.topLeft(), fill_rect.topRight())
            gradient.setColorAt(0.0, self._start_color)
            gradient.setColorAt(1.0, self._end_color)
            painter.setBrush(gradient)
            painter.drawPath(fill)


class AnalogClock(QWidget):
    """A decorative analog clock face with a smooth second hand."""

    def __init__(self, size: int = 132, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._hour = 0
        self._minute = 0
        self._second = 0.0

    def set_time(self, hour: int, minute: int, second: float) -> None:
        hour %= 12
        minute %= 60
        second %= 60
        if hour != self._hour or minute != self._minute or abs(second - self._second) > 0.01:
            self._hour = hour
            self._minute = minute
            self._second = second
            self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        side = min(self.width(), self.height())
        center = QPointF(self.width() / 2, self.height() / 2)
        radius = side / 2 - 4

        halo = QRadialGradient(center, radius * 1.25)
        halo.setColorAt(0.7, qcolor(ACCENT, 24))
        halo.setColorAt(1.0, qcolor(ACCENT, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo))
        painter.drawEllipse(center, radius * 1.22, radius * 1.22)

        face_rect = QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)
        face = QRadialGradient(QPointF(center.x() - radius * 0.3, center.y() - radius * 0.4), radius * 1.6)
        face.setColorAt(0.0, qcolor("#372A48"))
        face.setColorAt(0.65, qcolor("#231A31"))
        face.setColorAt(1.0, qcolor("#1B1426"))
        painter.setBrush(QBrush(face))
        rim = QLinearGradient(face_rect.topLeft(), face_rect.bottomRight())
        rim.setColorAt(0.0, qcolor("#FFFFFF", 100))
        rim.setColorAt(0.5, qcolor(ACCENT, 70))
        rim.setColorAt(1.0, qcolor(ACCENT_2, 55))
        painter.setPen(QPen(QBrush(rim), 1.8))
        painter.drawEllipse(face_rect)

        inner_pen = QPen(qcolor("#FFFFFF", 25), 1.0)
        painter.setPen(inner_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, radius * 0.86, radius * 0.86)

        painter.save()
        painter.translate(center)
        painter.setPen(Qt.PenStyle.NoPen)
        for index in range(12):
            angle = index * 30
            painter.save()
            painter.rotate(angle)
            if index % 3 == 0:
                painter.setBrush(qcolor("#FFFFFF", 200))
                painter.drawEllipse(QPointF(0, -radius * 0.78), 2.6, 2.6)
            else:
                painter.setBrush(qcolor("#FFFFFF", 90))
                painter.drawEllipse(QPointF(0, -radius * 0.79), 1.4, 1.4)
            painter.restore()

        hour_angle = (self._hour + self._minute / 60.0) * 30.0
        minute_angle = (self._minute + self._second / 60.0) * 6.0
        second_angle = self._second * 6.0

        painter.save()
        painter.rotate(hour_angle)
        hour_pen = QPen(qcolor("#F1E5FF", 245), max(3.5, radius * 0.07))
        hour_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(hour_pen)
        painter.drawLine(QPointF(0, radius * 0.08), QPointF(0, -radius * 0.43))
        painter.restore()

        painter.save()
        painter.rotate(minute_angle)
        minute_pen = QPen(qcolor("#FFFFFF", 245), max(2.4, radius * 0.045))
        minute_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(minute_pen)
        painter.drawLine(QPointF(0, radius * 0.1), QPointF(0, -radius * 0.64))
        painter.restore()

        painter.save()
        painter.rotate(second_angle)
        second_pen = QPen(qcolor(ACCENT), max(1.4, radius * 0.028))
        second_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(second_pen)
        painter.drawLine(QPointF(0, radius * 0.2), QPointF(0, -radius * 0.72))
        painter.restore()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor("#FFFFFF", 60))
        painter.drawEllipse(QPointF(0, 0), radius * 0.095, radius * 0.095)
        painter.setBrush(QColor(ACCENT))
        painter.drawEllipse(QPointF(0, 0), radius * 0.05, radius * 0.05)
        painter.restore()


class ToggleSwitch(QAbstractButton):
    """Small animated toggle button."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(48, 27)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._offset = 0.0
        self._animation = QPropertyAnimation(self, b"knobPosition", self)
        self._animation.setDuration(150)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    @pyqtProperty(float)
    def knobPosition(self) -> float:
        return self._offset

    @knobPosition.setter
    def knobPosition(self, value: float) -> None:
        self._offset = value
        self.update()

    def set_checked(self, checked: bool) -> None:
        """Update the visual state without emitting user-facing signals."""

        was_blocked = self.blockSignals(True)
        self.setChecked(checked)
        self.blockSignals(was_blocked)
        self._animation.stop()
        self._offset = 1.0 if checked else 0.0
        self.update()

    def _animate(self, checked: bool) -> None:
        self._animation.stop()
        self._animation.setStartValue(self._offset)
        self._animation.setEndValue(1.0 if checked else 0.0)
        self._animation.start()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            painter.setOpacity(0.42)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        track = rounded_path(rect, rect.height() / 2)
        if self.isChecked():
            gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
            gradient.setColorAt(0.0, QColor(ACCENT))
            gradient.setColorAt(1.0, QColor(ACCENT_2))
            painter.setPen(QPen(qcolor("#FFFFFF", 50), 1.0))
            painter.setBrush(QBrush(gradient))
        else:
            painter.setPen(QPen(qcolor("#FFFFFF", 35), 1.0))
            painter.setBrush(qcolor("#FFFFFF", 24))
        painter.drawPath(track)

        knob_size = rect.height() - 6
        knob_x = rect.left() + 3 + self._offset * (rect.width() - knob_size - 6)
        knob_rect = QRectF(knob_x, rect.top() + 3, knob_size, knob_size)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor("#3A2740", 90))
        painter.drawEllipse(knob_rect.translated(0, 1.5))
        painter.setBrush(QColor("#FFF9FE") if self.isChecked() else qcolor("#E9DFF2", 235))
        painter.drawEllipse(knob_rect)


class DropletTracker(QWidget):
    """A row (or two) of cute water drops showing today's cup progress."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._cups = 0
        self._goal = 8
        self._columns = 8
        self.setFixedHeight(36)

    def set_state(self, cups: int, goal: int) -> None:
        cups = max(0, int(cups))
        goal = max(1, int(goal))
        if cups == self._cups and goal == self._goal:
            return
        self._cups = cups
        self._goal = goal
        self._columns = min(goal, 8)
        rows = (goal + self._columns - 1) // self._columns
        self.setFixedHeight(rows * 30 + 2)
        self.updateGeometry()
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        columns = max(1, self._columns)
        rows = (self._goal + columns - 1) // columns
        cell_width = 28.0
        cell_height = 30.0
        total_width = columns * cell_width
        start_x = (self.width() - total_width) / 2 + cell_width / 2
        start_y = (self.height() - rows * cell_height) / 2 + cell_height / 2 - 1

        for index in range(self._goal):
            row = index // columns
            column = index % columns
            cx = start_x + column * cell_width
            cy = start_y + row * cell_height
            path = self._drop_path(cx, cy, 17.0, 24.0)
            if index < self._cups:
                gradient = QLinearGradient(cx, cy - 12, cx, cy + 12)
                gradient.setColorAt(0.0, QColor("#BDF4F4"))
                gradient.setColorAt(0.55, QColor("#89DEEA"))
                gradient.setColorAt(1.0, QColor("#62C6E4"))
                painter.setPen(QPen(qcolor("#FFFFFF", 105), 1.4))
                painter.setBrush(QBrush(gradient))
                painter.drawPath(path)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(qcolor("#FFFFFF", 150))
                painter.drawEllipse(QPointF(cx - 3.0, cy + 1.0), 2.2, 3.0)
            else:
                painter.setPen(QPen(qcolor("#FFFFFF", 50), 1.3))
                painter.setBrush(qcolor("#FFFFFF", 12))
                painter.drawPath(path)

    @staticmethod
    def _drop_path(cx: float, cy: float, width: float, height: float) -> QPainterPath:
        path = QPainterPath()
        path.moveTo(cx, cy - height * 0.52)
        path.cubicTo(
            cx - width * 0.18,
            cy - height * 0.25,
            cx - width * 0.5,
            cy - height * 0.02,
            cx - width * 0.5,
            cy + height * 0.19,
        )
        path.cubicTo(
            cx - width * 0.5,
            cy + height * 0.46,
            cx - width * 0.27,
            cy + height * 0.58,
            cx,
            cy + height * 0.58,
        )
        path.cubicTo(
            cx + width * 0.27,
            cy + height * 0.58,
            cx + width * 0.5,
            cy + height * 0.46,
            cx + width * 0.5,
            cy + height * 0.19,
        )
        path.cubicTo(
            cx + width * 0.5,
            cy - height * 0.02,
            cx + width * 0.18,
            cy - height * 0.25,
            cx,
            cy - height * 0.52,
        )
        path.closeSubpath()
        return path


@dataclass
class _Particle:
    kind: str
    pos: QPointF
    velocity: QPointF
    age: float
    life: float
    size: float
    color: QColor
    rotation: float
    spin: float


@dataclass
class _AmbientHeart:
    x: float
    y: float
    speed: float
    sway: float
    phase: float
    size: float
    color: QColor
    age: float
    life: float


class SpeechBubble(QWidget):
    """Click-through speech bubble that follows the pet."""

    MARGIN = 18
    PADDING_X = 18
    PADDING_Y = 13
    ARROW = 10
    RADIUS = 20
    MAX_TEXT_WIDTH = 272

    def __init__(self) -> None:
        super().__init__(None)
        flags = (
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setObjectName("SpeechBubble")

        self._text = ""
        self._accent = QColor(ACCENT)
        self._pet_rect = QRect()
        self._font = make_font(14)
        self._arrow_at_bottom = True
        self._arrow_x = 0.0
        self._body_width = 0.0
        self._body_height = 0.0
        self._body_rect = QRectF()
        self._text_rect = QRectF()
        self._hide_after_fade = False

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(190)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.finished.connect(self._on_fade_finished)

    def say(
        self,
        text: str,
        pet_rect: QRect,
        accent: str | None = None,
        duration: float | None = None,
    ) -> None:
        self._text = text.strip()
        if not self._text:
            return
        self._accent = QColor(accent) if accent else QColor(ACCENT)
        self._pet_rect = QRect(pet_rect)
        self._measure()

        self._hide_timer.stop()
        self._fade.stop()
        self._hide_after_fade = False
        self._place()

        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
        self.raise_()
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(1.0)
        self._fade.start()

        if duration is None:
            duration = min(8.0, max(3.2, 2.6 + len(self._text) * 0.075))
        self._hide_timer.start(int(duration * 1000))

    def follow(self, pet_rect: QRect) -> None:
        self._pet_rect = QRect(pet_rect)
        if self.isVisible() and self._text:
            self._place()

    def dismiss(self) -> None:
        self._hide_timer.stop()
        self._fade.stop()
        self._hide_after_fade = False
        self.hide()
        self.setWindowOpacity(1.0)

    def _measure(self) -> None:
        metrics = QFontMetrics(self._font)
        flags = int(Qt.TextFlag.TextWordWrap)
        measured = metrics.boundingRect(
            QRect(0, 0, self.MAX_TEXT_WIDTH, 10000),
            flags,
            self._text,
        )
        text_width = max(24, min(self.MAX_TEXT_WIDTH, measured.width()))
        text_height = max(metrics.height(), measured.height())
        self._body_width = max(110.0, text_width + self.PADDING_X * 2)
        self._body_height = text_height + self.PADDING_Y * 2
        self._update_rects()
        self.setFixedSize(
            round(self._body_width + self.MARGIN * 2),
            round(self._body_height + self.ARROW + self.MARGIN * 2),
        )

    def _update_rects(self) -> None:
        body_top = float(self.MARGIN if self._arrow_at_bottom else self.MARGIN + self.ARROW)
        self._body_rect = QRectF(self.MARGIN, body_top, self._body_width, self._body_height)
        self._text_rect = QRectF(
            self.MARGIN + self.PADDING_X,
            body_top + self.PADDING_Y,
            self._body_width - self.PADDING_X * 2,
            self._body_height - self.PADDING_Y * 2,
        )

    def _place(self) -> None:
        if self._pet_rect.isNull():
            return
        screen = QGuiApplication.screenAt(self._pet_rect.center()) or QGuiApplication.primaryScreen()
        available = screen.availableGeometry() if screen else QRect(0, 0, 1600, 900)
        pet = self._pet_rect

        above_y = pet.top() + 2 - self.height() + self.MARGIN
        if above_y >= available.top() + 6:
            self._arrow_at_bottom = True
            y = above_y
        else:
            self._arrow_at_bottom = False
            y = pet.bottom() - 2 - self.MARGIN

        self._update_rects()
        x = pet.center().x() - self.width() // 2
        x = max(available.left() + 4, min(x, available.right() - self.width() - 4))
        y = max(available.top() + 4, min(y, available.bottom() - self.height() - 4))

        if self._arrow_at_bottom:
            bottom_anchor = self._body_rect.left()
            right_anchor = self._body_rect.right()
            candidate = pet.center().x() - x
            self._arrow_x = max(bottom_anchor + self.RADIUS, min(right_anchor - self.RADIUS, candidate))
        else:
            candidate = pet.center().x() - x
            self._arrow_x = max(
                self._body_rect.left() + self.RADIUS,
                min(self._body_rect.right() - self.RADIUS, candidate),
            )

        self.move(int(x), int(y))

    def _fade_out(self) -> None:
        self._fade.stop()
        self._hide_after_fade = True
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _on_fade_finished(self) -> None:
        if self._hide_after_fade:
            self.hide()
            self.setWindowOpacity(1.0)
            self._hide_after_fade = False

    def paintEvent(self, event) -> None:
        del event
        if not self._text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        body = rounded_path(self._body_rect, self.RADIUS)
        tail = QPainterPath()
        if self._arrow_at_bottom:
            y = self._body_rect.bottom()
            tail.moveTo(self._arrow_x - 11, y - 0.5)
            tail.lineTo(self._arrow_x + 11, y - 0.5)
            tail.lineTo(self._arrow_x, y + self.ARROW)
        else:
            y = self._body_rect.top()
            tail.moveTo(self._arrow_x - 11, y + 0.5)
            tail.lineTo(self._arrow_x + 11, y + 0.5)
            tail.lineTo(self._arrow_x, y - self.ARROW)
        tail.closeSubpath()
        shape = body.united(tail)

        # Draw the soft shadow directly into this translucent window. Using a
        # QGraphicsDropShadowEffect here expands the update region beyond the
        # window and causes Qt's Windows layered-window update
        # (UpdateLayeredWindowIndirect) to fail with a dirty rect outside the
        # widget bounds.
        shadow_shape = shape.translated(0.0, 5.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 58))
        painter.drawPath(shadow_shape)
        for width, alpha in ((20, 8), (16, 12), (12, 16), (8, 20), (4, 24)):
            pen = QPen(QColor(0, 0, 0, alpha), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(shadow_shape)

        fill = QLinearGradient(self._body_rect.topLeft(), self._body_rect.bottomRight())
        fill.setColorAt(0.0, QColor("#342643"))
        fill.setColorAt(0.55, QColor("#2A1F37"))
        fill.setColorAt(1.0, QColor("#241A30"))
        painter.setPen(QPen(QBrush(self._accent), 1.2))
        painter.setBrush(QBrush(fill))
        painter.drawPath(shape)

        painter.setFont(self._font)
        painter.setPen(QColor(TEXT))
        painter.drawText(
            self._text_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap),
            self._text,
        )


class PetWindow(QWidget):
    """Transparent, frameless window that displays the pet image."""

    BASE_SIZE = 290
    SWAY_DEGREES = 5.0
    FLOAT_PERIOD_SECONDS = 3.8
    FLOAT_AMPLITUDE_RATIO = 0.028
    FLOAT_TICK_MS = 16

    clicked = pyqtSignal()
    drag_started = pyqtSignal()
    drag_finished = pyqtSignal(float, float)
    moved = pyqtSignal()
    menu_requested = pyqtSignal(QPoint)
    zoom_requested = pyqtSignal(int)
    close_requested = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setObjectName("PetWindow")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self._scale = 1.0
        self._image: QPixmap | None = None
        self._scaled_image: QPixmap | None = None
        self._locked = False
        self._squash = 0.0
        self._sway = 0.0
        self._float_phase = 0.0
        self._float_weight = 1.0
        self._float_offset = 0.0
        self._airborne = False
        self._shadow_source_key: int | None = None
        self._shadow_center_ratio = 0.5
        self._shadow_width_ratio = 0.0
        self._shadow_bottom_ratio = 1.0
        self._accent = QColor(ACCENT)
        self._allow_close = False

        self._pressed = False
        self._dragging = False
        self._press_global = QPoint()
        self._drag_offset = QPoint()
        self._drag_samples: list[tuple[float, QPointF]] = []

        self._particles: list[_Particle] = []
        self._particle_timer = QTimer(self)
        self._particle_timer.timeout.connect(self._advance_particles)
        self._rng = random.Random()

        self._jelly_animation = QPropertyAnimation(self, b"squash", self)
        self._jelly_animation.setDuration(420)
        for progress, squash in (
            (0.0, 0.0),
            (0.15, 1.0),
            (0.34, -0.75),
            (0.52, 0.42),
            (0.70, -0.22),
            (0.85, 0.10),
            (1.0, 0.0),
        ):
            self._jelly_animation.setKeyValueAt(progress, squash)

        self._swing_animation = QPropertyAnimation(self, b"sway", self)
        self._swing_animation.setDuration(720)
        self._swing_animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        for progress, angle in (
            (0.0, 0.0),
            (0.18, self.SWAY_DEGREES),
            (0.42, -self.SWAY_DEGREES * 0.75),
            (0.64, self.SWAY_DEGREES * 0.45),
            (0.82, -self.SWAY_DEGREES * 0.22),
            (1.0, 0.0),
        ):
            self._swing_animation.setKeyValueAt(progress, angle)

        self._drag_sway_animation = QPropertyAnimation(self, b"sway", self)
        self._drag_sway_animation.setDuration(960)
        self._drag_sway_animation.setLoopCount(-1)
        self._drag_sway_animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        for progress, angle in (
            (0.0, 0.0),
            (0.25, self.SWAY_DEGREES),
            (0.5, 0.0),
            (0.75, -self.SWAY_DEGREES),
            (1.0, 0.0),
        ):
            self._drag_sway_animation.setKeyValueAt(progress, angle)

        self._settle_sway_animation = QPropertyAnimation(self, b"sway", self)
        self._settle_sway_animation.setDuration(240)
        self._settle_sway_animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._ambient_hearts: list[_AmbientHeart] = []
        self._ambient_timer = QTimer(self)
        self._ambient_timer.setInterval(33)
        self._ambient_timer.timeout.connect(self._advance_ambient_hearts)
        self._ambient_spawn_in = 0.0
        self._float_timer = QTimer(self)
        self._float_timer.setInterval(self.FLOAT_TICK_MS)
        self._float_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._float_timer.timeout.connect(self._advance_float)
        self._float_last_tick = time.monotonic()

        self.setFixedSize(self.BASE_SIZE, self.BASE_SIZE)

    def set_accent(self, accent: str) -> None:
        self._accent = QColor(accent)

    def set_action(self, image: QPixmap) -> None:
        self._image = image if image is not None and not image.isNull() else None
        self._rescale_image()
        self._update_shadow_metrics()
        self.update()

    @pyqtProperty(float)
    def squash(self) -> float:
        return self._squash

    @squash.setter
    def squash(self, value: float) -> None:
        self._squash = float(value)
        self.update()

    @pyqtProperty(float)
    def sway(self) -> float:
        return self._sway

    @sway.setter
    def sway(self, value: float) -> None:
        self._sway = float(value)
        self.update()

    def bounce(self) -> None:
        """Play a short squash-and-stretch reaction around the image base."""

        self._jelly_animation.stop()
        self.squash = 0.0
        self._jelly_animation.start()

    def swing(self) -> None:
        """Play a short metronome-like swing for a click."""

        self._stop_sway_animations()
        self.sway = 0.0
        self._swing_animation.start()

    def start_dragging_sway(self) -> None:
        self._stop_sway_animations()
        self.sway = 0.0
        self._drag_sway_animation.start()

    def stop_dragging_sway(self) -> None:
        self._drag_sway_animation.stop()
        self._swing_animation.stop()
        if abs(self._sway) > 0.05:
            self._settle_sway_animation.stop()
            self._settle_sway_animation.setStartValue(self._sway)
            self._settle_sway_animation.setEndValue(0.0)
            self._settle_sway_animation.start()
        else:
            self.sway = 0.0

    def _stop_sway_animations(self) -> None:
        self._swing_animation.stop()
        self._drag_sway_animation.stop()
        self._settle_sway_animation.stop()

    def set_airborne(self, airborne: bool) -> None:
        self._airborne = bool(airborne)

    def _float_amplitude(self) -> float:
        return max(3.0, self.width() * self.FLOAT_AMPLITUDE_RATIO)

    def set_scale(self, scale: float) -> None:
        scale = max(0.55, min(1.7, float(scale)))
        if abs(scale - self._scale) < 1e-4:
            return
        self._scale = scale
        side = max(100, round(self.BASE_SIZE * scale))
        self.setFixedSize(side, side)
        self._rescale_image()
        self.update()

    def set_locked(self, locked: bool) -> None:
        self._locked = bool(locked)
        if self._locked:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def prepare_for_quit(self) -> None:
        self._allow_close = True

    def set_always_on_top(self, enabled: bool) -> None:
        visible = self.isVisible()
        position = self.pos()
        flags = self.windowFlags()
        flags &= ~Qt.WindowType.WindowStaysOnTopHint
        if enabled:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if visible:
            self.move(position)
            self.show()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._seed_ambient_hearts()
        if not self._ambient_timer.isActive():
            self._ambient_timer.start()
        self._float_last_tick = time.monotonic()
        if not self._float_timer.isActive():
            self._float_timer.start()

    def hideEvent(self, event) -> None:
        self._stop_sway_animations()
        self.sway = 0.0
        self._ambient_timer.stop()
        self._float_timer.stop()
        super().hideEvent(event)

    def _rescale_image(self) -> None:
        if self._image is None or self._image.isNull():
            self._scaled_image = None
            return
        side = max(1, min(self.width(), self.height()))
        self._scaled_image = self._image.scaled(
            side,
            side,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )

    def _new_ambient_heart(self, *, seeded: bool = False) -> _AmbientHeart:
        speed = self._rng.uniform(30.0, 52.0)
        color_name = self._rng.choice(("#FF8FBE", "#7DCBFF", "#FFADCF", "#96D6FF"))
        if self._rng.random() < 0.55:
            if self._rng.random() < 0.5:
                x = self._rng.uniform(8.0, max(9.0, self.width() * 0.34))
            else:
                x = self._rng.uniform(self.width() * 0.66, max(8.0, self.width() - 8.0))
        else:
            x = self._rng.uniform(16.0, max(17.0, self.width() - 16.0))
        y = self.height() + self._rng.uniform(4.0, 18.0)
        if seeded:
            y = self.height() * self._rng.uniform(0.62, 1.0)
        return _AmbientHeart(
            x=x,
            y=y,
            speed=speed,
            sway=self._rng.uniform(5.0, 14.0),
            phase=self._rng.uniform(0.0, math.tau),
            size=self._rng.uniform(5.6, 10.2),
            color=QColor(color_name),
            age=0.0,
            life=(self.height() + 28.0) / speed * self._rng.uniform(0.86, 1.1),
        )

    def _seed_ambient_hearts(self) -> None:
        if self._ambient_hearts:
            return
        for _ in range(6):
            self._ambient_hearts.append(self._new_ambient_heart(seeded=True))
        self._ambient_spawn_in = self._rng.uniform(0.3, 0.8)

    def _advance_ambient_hearts(self) -> None:
        delta = 0.033
        alive: list[_AmbientHeart] = []
        for heart in self._ambient_hearts:
            heart.age += delta
            if heart.age >= heart.life:
                continue
            heart.y -= heart.speed * delta
            heart.x += math.sin(heart.phase + heart.age * 2.4) * heart.sway * delta
            if heart.y > -24.0:
                alive.append(heart)
        self._ambient_hearts = alive
        self._ambient_spawn_in -= delta
        if self._ambient_spawn_in <= 0.0:
            self._ambient_hearts.append(self._new_ambient_heart())
            self._ambient_spawn_in = self._rng.uniform(0.4, 0.95)
        if not self._float_timer.isActive():
            self.update()

    def _advance_float(self) -> None:
        now = time.monotonic()
        elapsed = max(0.001, min(0.05, now - self._float_last_tick))
        self._float_last_tick = now
        self._float_phase = (
            self._float_phase + elapsed * math.tau / self.FLOAT_PERIOD_SECONDS
        ) % math.tau
        target_weight = 0.0 if self._dragging or self._airborne else 1.0
        blend = 1.0 - math.exp(-elapsed / 0.22)
        self._float_weight += (target_weight - self._float_weight) * blend
        amplitude = self._float_amplitude()
        self._float_offset = (
            -amplitude
            * 0.5
            * (1.0 - math.cos(self._float_phase))
            * self._float_weight
        )
        self.update()

    def _update_shadow_metrics(self) -> None:
        if self._image is None or self._image.isNull():
            self._shadow_source_key = None
            self._shadow_width_ratio = 0.0
            return
        source_key = id(self._image)
        if source_key == self._shadow_source_key:
            return
        self._shadow_source_key = source_key

        image = self._image.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        width, height = image.width(), image.height()
        if width <= 0 or height <= 0:
            self._shadow_width_ratio = 0.0
            return
        pointer = image.constBits()
        pointer.setsize(image.sizeInBytes())
        data = bytes(pointer)
        stride = image.bytesPerLine()
        threshold = 64

        min_x, min_y = width, height
        max_x = max_y = -1
        for y in range(height):
            start = y * stride
            alphas = data[start : start + width * 4][3::4]
            if max(alphas) <= threshold:
                continue
            if min_y == height:
                min_y = y
            max_y = y
            first = next(index for index, alpha in enumerate(alphas) if alpha > threshold)
            last = (
                width
                - 1
                - next(
                    index for index, alpha in enumerate(reversed(alphas)) if alpha > threshold
                )
            )
            min_x = min(min_x, first)
            max_x = max(max_x, last)

        if max_y < 0:
            self._shadow_width_ratio = 0.0
            return

        bbox_width = max_x - min_x + 1
        bbox_height = max_y - min_y + 1
        band_height = max(4, round(bbox_height * 0.18))
        band_top = max(min_y, max_y - band_height + 1)
        band_min_x, band_max_x = width, -1
        for y in range(band_top, max_y + 1):
            start = y * stride
            alphas = data[start : start + width * 4][3::4]
            if max(alphas) <= threshold:
                continue
            first = next(index for index, alpha in enumerate(alphas) if alpha > threshold)
            last = (
                width
                - 1
                - next(
                    index for index, alpha in enumerate(reversed(alphas)) if alpha > threshold
                )
            )
            band_min_x = min(band_min_x, first)
            band_max_x = max(band_max_x, last)
        if band_max_x < 0:
            band_min_x, band_max_x = min_x, max_x
        band_width = band_max_x - band_min_x + 1

        # 横躺、趴卧等横向占比更高的动作，阴影也要跟着更宽。
        footprint_width = float(band_width)
        center_x = (band_min_x + band_max_x + 1) / 2.0
        if bbox_width > bbox_height * 1.25:
            wide_width = bbox_width * 0.85
            if wide_width > footprint_width:
                footprint_width = wide_width
                center_x = (min_x + max_x + 1) / 2.0

        self._shadow_center_ratio = max(0.0, min(1.0, center_x / width))
        self._shadow_width_ratio = min(1.0, footprint_width * 1.28 / width)
        self._shadow_bottom_ratio = min(1.0, (max_y + 1) / height)

    def _paint_shadow(self, painter: QPainter) -> None:
        if (
            self._shadow_width_ratio <= 0.0
            or self._scaled_image is None
            or self._scaled_image.isNull()
        ):
            return
        image_width = self._scaled_image.width()
        image_height = self._scaled_image.height()
        base_x = (self.width() - image_width) / 2.0
        base_y = (self.height() - image_height) / 2.0
        lift = max(
            0.0,
            min(1.0, -self._float_offset / max(1.0, self._float_amplitude())),
        )
        shadow_width = self._shadow_width_ratio * image_width * (1.0 - 0.22 * lift)
        if shadow_width < 4.0:
            return
        shadow_height = max(8.0, min(30.0, shadow_width * 0.22)) * (1.0 - 0.14 * lift)
        center_x = base_x + self._shadow_center_ratio * image_width
        baseline = base_y + self._shadow_bottom_ratio * image_height
        center_y = min(
            baseline - shadow_height * 0.05,
            self.height() - shadow_height * 0.35 - 1.0,
        )
        alpha = round(140 * (1.0 - 0.38 * lift))
        if alpha <= 0:
            return

        gradient = QRadialGradient(QPointF(0.0, 0.0), 1.0)
        gradient.setColorAt(0.0, QColor(6, 3, 12, alpha))
        gradient.setColorAt(0.58, QColor(6, 3, 12, round(alpha * 0.45)))
        gradient.setColorAt(1.0, QColor(6, 3, 12, 0))
        painter.save()
        painter.translate(center_x, center_y)
        painter.scale(shadow_width / 2.0, shadow_height / 2.0)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        painter.drawEllipse(QPointF(0.0, 0.0), 1.0, 1.0)
        painter.restore()

    def celebrate(self, kind: str = "hearts", count: int | None = None) -> None:
        if kind == "hearts":
            count = count or 8
            palette = [self._accent, QColor(ACCENT_SOFT), QColor(ACCENT_2), QColor("#FFFFFF")]
            for _ in range(count):
                self._particles.append(
                    _Particle(
                        kind="hearts",
                        pos=QPointF(
                            self.width() * (0.30 + self._rng.random() * 0.40),
                            self.height() * (0.28 + self._rng.random() * 0.34),
                        ),
                        velocity=QPointF(
                            self._rng.uniform(-18, 18),
                            self._rng.uniform(-65, -30),
                        ),
                        age=0.0,
                        life=self._rng.uniform(1.15, 1.9),
                        size=self._rng.uniform(7.5, 13.0),
                        color=QColor(self._rng.choice(palette)),
                        rotation=self._rng.uniform(-16, 16),
                        spin=self._rng.uniform(-35, 35),
                    )
                )
        else:
            count = count or 14
            palette = [self._accent, QColor(GOLD), QColor(ACCENT_2), QColor("#FFFFFF")]
            for _ in range(count):
                angle = self._rng.uniform(0, math.tau)
                speed = self._rng.uniform(20, 80)
                self._particles.append(
                    _Particle(
                        kind="sparkles",
                        pos=QPointF(
                            self.width() * (0.36 + self._rng.random() * 0.28),
                            self.height() * (0.34 + self._rng.random() * 0.24),
                        ),
                        velocity=QPointF(math.cos(angle) * speed, math.sin(angle) * speed - 26),
                        age=0.0,
                        life=self._rng.uniform(0.65, 1.35),
                        size=self._rng.uniform(3.5, 8.5),
                        color=QColor(self._rng.choice(palette)),
                        rotation=self._rng.uniform(0, 360),
                        spin=self._rng.uniform(-110, 110),
                    )
                )

        if not self._particle_timer.isActive():
            self._particle_timer.start(33)
        self.update()

    def _advance_particles(self) -> None:
        delta = 0.033
        alive: list[_Particle] = []
        for particle in self._particles:
            particle.age += delta
            if particle.age >= particle.life:
                continue
            particle.pos += particle.velocity * delta
            particle.velocity *= 0.994
            particle.rotation += particle.spin * delta
            alive.append(particle)
        self._particles = alive
        if not self._particles:
            self._particle_timer.stop()
        self.update()

    def start_drag_preview(self) -> None:
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def _finish_drag_preview(self) -> None:
        if self._locked:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self._dragging = False
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
            self._drag_samples = [(time.monotonic(), event.globalPosition())]
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._pressed or not (event.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(event)
            return
        current = event.globalPosition().toPoint()
        if not self._locked:
            now = time.monotonic()
            self._drag_samples.append((now, QPointF(current)))
            cutoff = now - 0.16
            self._drag_samples = [
                sample for sample in self._drag_samples if sample[0] >= cutoff
            ]
        if not self._dragging:
            if (current - self._press_global).manhattanLength() < max(6, QApplication.startDragDistance()):
                event.accept()
                return
            self._dragging = True
            self.start_drag_preview()
            self.drag_started.emit()
        if not self._locked:
            self.move(current - self._drag_offset)
        event.accept()

    def _release_velocity(self) -> QPointF:
        now = time.monotonic()
        samples = [
            sample for sample in self._drag_samples if now - sample[0] <= 0.16
        ]
        if len(samples) < 2 or now - samples[-1][0] > 0.12:
            return QPointF(0.0, 0.0)
        first_time, first_position = samples[0]
        last_time, last_position = samples[-1]
        elapsed = last_time - first_time
        if elapsed <= 0.005:
            return QPointF(0.0, 0.0)
        return QPointF(
            (last_position.x() - first_position.x()) / elapsed,
            (last_position.y() - first_position.y()) / elapsed,
        )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self._pressed:
            super().mouseReleaseEvent(event)
            return
        was_dragging = self._dragging
        velocity = self._release_velocity() if was_dragging else QPointF(0.0, 0.0)
        self._pressed = False
        self._dragging = False
        self._drag_samples = []
        self._finish_drag_preview()
        if was_dragging:
            self.drag_finished.emit(velocity.x(), velocity.y())
        else:
            self.clicked.emit()
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        # Double-click is deliberately inert: it must not open the dashboard.
        if event.button() == Qt.MouseButton.LeftButton:
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(event.angleDelta().y())
            event.accept()
            return
        super().wheelEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu_requested.emit(event.globalPos())
        event.accept()

    def closeEvent(self, event) -> None:
        if self._allow_close:
            event.accept()
            return
        self.close_requested.emit()
        event.ignore()

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self.moved.emit()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        for heart in self._ambient_hearts:
            fade_in = min(1.0, heart.age / 0.7)
            fade_out = max(0.0, min(1.0, (heart.life - heart.age) / 1.3))
            painter.save()
            painter.setOpacity(0.8 * min(fade_in, fade_out))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(heart.color)
            painter.drawPath(heart_path(heart.x, heart.y, heart.size))
            painter.restore()

        self._paint_shadow(painter)

        if self._scaled_image is not None and not self._scaled_image.isNull():
            x = (self.width() - self._scaled_image.width()) / 2.0
            y = (self.height() - self._scaled_image.height()) / 2.0
            if (
                abs(self._squash) > 1e-4
                or abs(self._sway) > 1e-2
                or abs(self._float_offset) > 1e-2
            ):
                scale_x = 1.0 + 0.06 * self._squash
                scale_y = 1.0 - 0.08 * self._squash
                anchor_x = self.width() / 2.0
                anchor_y = y + self._scaled_image.height() + self._float_offset
                painter.save()
                painter.translate(anchor_x, anchor_y)
                painter.rotate(self._sway)
                painter.scale(scale_x, scale_y)
                painter.drawPixmap(
                    QPointF(
                        -self._scaled_image.width() / 2.0,
                        -self._scaled_image.height(),
                    ),
                    self._scaled_image,
                )
                painter.restore()
            else:
                painter.drawPixmap(QPointF(x, y), self._scaled_image)

        for particle in self._particles:
            life_progress = particle.age / particle.life
            alpha = max(0.0, 1.0 - life_progress)
            painter.save()
            painter.setOpacity(alpha)
            painter.translate(particle.pos)
            painter.rotate(particle.rotation)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(particle.color)
            if particle.kind == "hearts":
                painter.drawPath(heart_path(0, 0, particle.size * (0.85 + life_progress * 0.2)))
            else:
                painter.drawPath(
                    star_path(
                        0,
                        0,
                        particle.size * (0.8 + (1.0 - life_progress) * 0.45),
                        particle.size * 0.26,
                    )
                )
            painter.restore()
