#!/usr/bin/env python3
"""PyQt6 interface for the four-corner background remover."""

from __future__ import annotations

import re
import sys
from pathlib import Path

from PIL import Image
from PyQt6.QtCore import (
    QPointF,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QColorDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from background_remover import (
    CUSTOM_COLOR_RANGES,
    DEFAULT_INPUT_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_REMOVE_RECT,
    DEFAULT_TOLERANCE,
    SUPPORTED_EXTENSIONS,
    NormalizedRect,
    RGBRange,
    remove_background,
)
from petapp.theme import (
    ACCENT,
    ACCENT_2,
    BG_BOTTOM,
    BG_TOP,
    DANGER,
    MUTED,
    TEXT,
    apply_theme,
    make_font,
    qcolor,
)
from petapp.widgets import ToggleSwitch, alert

PROGRESS_STYLE = """
QProgressBar {
    min-height: 6px;
    max-height: 6px;
    border: none;
    border-radius: 3px;
    background-color: rgba(255, 255, 255, 0.08);
    text-align: center;
    color: transparent;
}
QProgressBar::chunk {
    border-radius: 3px;
    background-color: qlineargradient(
        x1: 0, y1: 0, x2: 1, y2: 0,
        stop: 0 #FFA3BE, stop: 0.6 #E8A6FF, stop: 1 #AFC5FF
    );
}
"""

BROWSE_HINT = "浏览模式 · 滚轮缩放，放大后可拖动查看细节"


def label(text: str = "", object_name: str | None = None, *, wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    if object_name:
        widget.setObjectName(object_name)
    widget.setWordWrap(wrap)
    return widget


def button(text: str, variant: str = "secondary", *, checkable: bool = False) -> QPushButton:
    widget = QPushButton(text)
    widget.setProperty("variant", variant)
    widget.setCheckable(checkable)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def card() -> QFrame:
    frame = QFrame()
    frame.setProperty("variant", "card")
    return frame


def pil_to_qimage(image: Image.Image) -> QImage:
    """Convert a Pillow image into a detached RGBA QImage."""

    rgba = image.convert("RGBA")
    data = rgba.tobytes("raw", "RGBA")
    return QImage(
        data,
        rgba.width,
        rgba.height,
        rgba.width * 4,
        QImage.Format.Format_RGBA8888,
    ).copy()


def _natural_key(value: str) -> list[tuple[int, object]]:
    parts = []
    for part in re.split(r"(\d+)", value.lower()):
        parts.append((0, int(part)) if part.isdigit() else (1, part))
    return parts


def _list_images(folder: Path) -> list[Path]:
    try:
        files = [
            path
            for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
        ]
    except OSError:
        return []
    return sorted(files, key=lambda path: _natural_key(path.name))


def _make_swatch_icon(rgb: tuple[int, int, int]) -> QIcon:
    pixmap = QPixmap(30, 30)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(qcolor("#FFFFFF", 95), 1.2))
    painter.setBrush(QColor(*rgb))
    painter.drawRoundedRect(QRectF(3, 3, 24, 24), 7, 7)
    painter.end()
    return QIcon(pixmap)


def _make_thumbnail_icon(path: Path, size: int = 58) -> QIcon:
    try:
        with Image.open(path) as image:
            thumbnail = image.convert("RGBA")
            thumbnail.thumbnail((size, size), Image.Resampling.LANCZOS)
            return QIcon(QPixmap.fromImage(pil_to_qimage(thumbnail)))
    except Exception:  # noqa: BLE001 - a broken thumbnail must not stop the list
        return QIcon()


class PreviewCanvas(QWidget):
    """Zoomable image preview with transparency, eyedropper and rectangle tools."""

    MIN_ZOOM = 1.0
    MAX_ZOOM = 12.0
    ZOOM_STEP = 1.25

    color_picked = pyqtSignal(QColor)
    rect_selected = pyqtSignal(float, float, float, float)
    zoom_changed = pyqtSignal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(380, 280)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._source: QImage | None = None
        self._result: QImage | None = None
        self._show_result = True
        self._mode = "browse"
        self._overlay_rect: NormalizedRect | None = None
        self._dragging = False
        self._drag_start = QPointF()
        self._drag_current = QPointF()
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self._panning = False
        self._pan_start = QPointF()
        self._pan_origin = QPointF()
        self.setToolTip(
            "滚轮缩放；浏览模式下左键拖动图片，其他工具下按住鼠标中键拖动"
        )

    def set_images(self, source: QImage | None, result: QImage | None) -> None:
        source_changed = source is not self._source
        self._source = source
        self._result = result
        if source_changed:
            self._dragging = False
            self._panning = False
            self._zoom = self.MIN_ZOOM
            self._pan = QPointF(0.0, 0.0)
            self._update_cursor()
            self.zoom_changed.emit(self._zoom)
        self.update()

    def set_show_result(self, show_result: bool) -> None:
        if self._show_result != show_result:
            self._show_result = show_result
            self.update()

    def set_overlay_rect(self, rect: NormalizedRect | None) -> None:
        self._overlay_rect = rect
        self.update()

    def set_mode(self, mode: str) -> None:
        if mode not in {"browse", "pick", "rect"}:
            raise ValueError(f"Unknown preview mode: {mode}")
        self._mode = mode
        self._dragging = False
        self._panning = False
        self._update_cursor()
        self.update()

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def has_image(self) -> bool:
        return self._source is not None and not self._source.isNull()

    def _viewport_rect(self) -> QRectF:
        return QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)

    def _fit_scale(self) -> float:
        if not self.has_image:
            return 0.0
        assert self._source is not None
        available = QRectF(self.rect()).adjusted(18.0, 18.0, -18.0, -18.0)
        if available.width() <= 0 or available.height() <= 0:
            return 0.0
        return min(
            available.width() / self._source.width(),
            available.height() / self._source.height(),
        )

    def _display_size(self) -> tuple[float, float]:
        if not self.has_image:
            return 0.0, 0.0
        assert self._source is not None
        scale = self._fit_scale() * self._zoom
        return self._source.width() * scale, self._source.height() * scale

    def _clamp_pan(self) -> None:
        if not self.has_image:
            self._pan = QPointF(0.0, 0.0)
            return
        width, height = self._display_size()
        viewport = self._viewport_rect()
        limit_x = max(0.0, (width - viewport.width()) / 2.0)
        limit_y = max(0.0, (height - viewport.height()) / 2.0)
        self._pan = QPointF(
            max(-limit_x, min(limit_x, self._pan.x())),
            max(-limit_y, min(limit_y, self._pan.y())),
        )

    def _can_pan(self) -> bool:
        if not self.has_image:
            return False
        width, height = self._display_size()
        viewport = self._viewport_rect()
        return width > viewport.width() + 0.5 or height > viewport.height() + 0.5

    def _update_cursor(self) -> None:
        if self._panning:
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self._mode == "browse":
            self.setCursor(
                Qt.CursorShape.OpenHandCursor if self._can_pan() else Qt.CursorShape.ArrowCursor
            )
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def _image_rect(self) -> QRectF | None:
        if not self.has_image:
            return None
        assert self._source is not None
        width, height = self._display_size()
        if width <= 0 or height <= 0:
            return None
        center = self._viewport_rect().center()
        return QRectF(
            center.x() - width / 2.0 + self._pan.x(),
            center.y() - height / 2.0 + self._pan.y(),
            width,
            height,
        )

    def set_zoom(self, zoom: float, anchor: QPointF | None = None) -> None:
        if not self.has_image:
            return
        zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(zoom)))
        if abs(zoom - self._zoom) < 1e-4:
            return
        old_rect = self._image_rect()
        if old_rect is None:
            return
        viewport = self._viewport_rect()
        if anchor is None or not old_rect.contains(anchor):
            anchor = viewport.center()
        factor = zoom / self._zoom
        offset = anchor - old_rect.center()
        new_center = anchor - offset * factor
        self._zoom = zoom
        self._pan = new_center - viewport.center()
        self._clamp_pan()
        self._update_cursor()
        self.zoom_changed.emit(self._zoom)
        self.update()

    def zoom_in(self) -> None:
        self.set_zoom(self._zoom * self.ZOOM_STEP)

    def zoom_out(self) -> None:
        self.set_zoom(self._zoom / self.ZOOM_STEP)

    def reset_zoom(self) -> None:
        if not self.has_image:
            return
        changed = abs(self._zoom - self.MIN_ZOOM) > 1e-4 or not self._pan.isNull()
        self._zoom = self.MIN_ZOOM
        self._pan = QPointF(0.0, 0.0)
        self._dragging = False
        self._panning = False
        self._update_cursor()
        if changed:
            self.zoom_changed.emit(self._zoom)
        self.update()

    def _normalized_rect_to_widget(self, rect: NormalizedRect) -> QRectF | None:
        image_rect = self._image_rect()
        if image_rect is None:
            return None
        return QRectF(
            image_rect.left() + rect.left * image_rect.width(),
            image_rect.top() + rect.top * image_rect.height(),
            (rect.right - rect.left) * image_rect.width(),
            (rect.bottom - rect.top) * image_rect.height(),
        )

    @staticmethod
    def _clip_point(point: QPointF, rect: QRectF) -> QPointF:
        return QPointF(
            min(max(point.x(), rect.left()), rect.right()),
            min(max(point.y(), rect.top()), rect.bottom()),
        )

    def _start_pan(self, position: QPointF) -> None:
        self._panning = True
        self._pan_start = QPointF(position)
        self._pan_origin = QPointF(self._pan)
        self._dragging = False
        self._update_cursor()

    def mousePressEvent(self, event) -> None:
        if not self.has_image:
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            if self._can_pan():
                self._start_pan(event.position())
                event.accept()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._mode == "browse":
            if self._can_pan():
                self._start_pan(event.position())
                event.accept()
            return
        image_rect = self._image_rect()
        if image_rect is None or not image_rect.contains(event.position()):
            return
        if self._mode == "pick":
            assert self._source is not None
            normalized = self._normalized_point(event.position())
            if normalized is not None:
                nx, ny = normalized
                px = min(self._source.width() - 1, max(0, int(nx * self._source.width())))
                py = min(self._source.height() - 1, max(0, int(ny * self._source.height())))
                color = self._source.pixelColor(px, py)
                self.color_picked.emit(QColor(color.red(), color.green(), color.blue()))
                event.accept()
            return
        if self._mode == "rect":
            self._dragging = True
            self._drag_start = self._clip_point(event.position(), image_rect)
            self._drag_current = self._drag_start
            self.update()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            self._pan = self._pan_origin + (event.position() - self._pan_start)
            self._clamp_pan()
            self.update()
            event.accept()
            return
        if not self._dragging:
            return
        image_rect = self._image_rect()
        if image_rect is None:
            return
        self._drag_current = self._clip_point(event.position(), image_rect)
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._panning:
            self._panning = False
            self._update_cursor()
            self.update()
            event.accept()
            return
        if not self._dragging or event.button() != Qt.MouseButton.LeftButton:
            return
        self._dragging = False
        image_rect = self._image_rect()
        if image_rect is None or image_rect.width() <= 0 or image_rect.height() <= 0:
            self.update()
            return
        start = self._drag_start
        end = self._clip_point(event.position(), image_rect)
        left, top = min(start.x(), end.x()), min(start.y(), end.y())
        right, bottom = max(start.x(), end.x()), max(start.y(), end.y())
        if right - left < 4 or bottom - top < 4:
            self.update()
            return
        self.rect_selected.emit(
            (left - image_rect.left()) / image_rect.width(),
            (top - image_rect.top()) / image_rect.height(),
            (right - image_rect.left()) / image_rect.width(),
            (bottom - image_rect.top()) / image_rect.height(),
        )
        self.update()
        event.accept()

    def wheelEvent(self, event) -> None:
        if not self.has_image:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.15 ** (delta / 120.0)
        self.set_zoom(self._zoom * factor, anchor=event.position())
        event.accept()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._clamp_pan()
        self._update_cursor()

    def _normalized_point(self, point: QPointF) -> tuple[float, float] | None:
        image_rect = self._image_rect()
        if image_rect is None:
            return None
        if not image_rect.contains(point):
            return None
        return (
            (point.x() - image_rect.left()) / image_rect.width(),
            (point.y() - image_rect.top()) / image_rect.height(),
        )

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        canvas_rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        canvas_path = QPainterPath()
        canvas_path.addRoundedRect(canvas_rect, 16, 16)
        painter.setClipPath(canvas_path)

        background = QLinearGradient(canvas_rect.topLeft(), canvas_rect.bottomRight())
        background.setColorAt(0.0, QColor("#171220"))
        background.setColorAt(1.0, QColor("#0F0C17"))
        painter.fillPath(canvas_path, background)

        if not self.has_image:
            self._paint_empty_state(painter)
            painter.setClipping(False)
            painter.setPen(QPen(qcolor("#FFFFFF", 28), 1.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(canvas_path)
            return

        image_rect = self._image_rect()
        if image_rect is not None:
            visible_rect = image_rect.intersected(QRectF(self.rect()))
            if not visible_rect.isEmpty():
                painter.save()
                painter.setClipRect(visible_rect, Qt.ClipOperation.IntersectClip)
                painter.fillRect(visible_rect, QColor("#16121F"))
                tile = 14
                first_col = int((visible_rect.left() - image_rect.left()) // tile)
                first_row = int((visible_rect.top() - image_rect.top()) // tile)
                last_col = int((visible_rect.right() - image_rect.left()) // tile)
                last_row = int((visible_rect.bottom() - image_rect.top()) // tile)
                painter.setPen(Qt.PenStyle.NoPen)
                for row in range(first_row, last_row + 1):
                    y = image_rect.top() + row * tile
                    for col in range(first_col, last_col + 1):
                        if (row + col) % 2 == 0:
                            x = image_rect.left() + col * tile
                            painter.fillRect(QRectF(x, y, tile, tile), QColor("#211A2B"))
                painter.restore()

                image = self._source
                if self._show_result and self._result is not None and not self._result.isNull():
                    image = self._result
                assert image is not None
                source_rect = QRectF(
                    (visible_rect.left() - image_rect.left())
                    / image_rect.width()
                    * image.width(),
                    (visible_rect.top() - image_rect.top())
                    / image_rect.height()
                    * image.height(),
                    visible_rect.width() / image_rect.width() * image.width(),
                    visible_rect.height() / image_rect.height() * image.height(),
                )
                painter.save()
                painter.setClipRect(visible_rect, Qt.ClipOperation.IntersectClip)
                painter.drawImage(visible_rect, image, source_rect)
                painter.setPen(QPen(qcolor("#FFFFFF", 35), 1.0))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(image_rect)
                painter.restore()

                overlay_rect = None if self._dragging else self._overlay_rect
                if overlay_rect is not None:
                    widget_rect = self._normalized_rect_to_widget(overlay_rect)
                    if widget_rect is not None:
                        self._paint_rect_overlay(painter, widget_rect)
                if self._dragging:
                    left = min(self._drag_start.x(), self._drag_current.x())
                    top = min(self._drag_start.y(), self._drag_current.y())
                    right = max(self._drag_start.x(), self._drag_current.x())
                    bottom = max(self._drag_start.y(), self._drag_current.y())
                    self._paint_rect_overlay(
                        painter,
                        QRectF(left, top, right - left, bottom - top),
                    )

        painter.setClipping(False)
        painter.setPen(QPen(qcolor("#FFFFFF", 28), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(canvas_path)

    def _paint_empty_state(self, painter: QPainter) -> None:
        center = QPointF(self.width() / 2, self.height() / 2 - 12)
        icon_rect = QRectF(center.x() - 34, center.y() - 46, 68, 58)
        painter.setPen(QPen(qcolor("#FFFFFF", 45), 1.6, Qt.PenStyle.DashLine))
        painter.setBrush(qcolor("#FFFFFF", 10))
        painter.drawRoundedRect(icon_rect, 14, 14)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor(ACCENT_2, 105))
        painter.drawEllipse(QPointF(icon_rect.left() + 21, icon_rect.top() + 19), 6, 6)
        mountain = QPainterPath()
        mountain.moveTo(icon_rect.left() + 12, icon_rect.bottom() - 11)
        mountain.lineTo(icon_rect.left() + 28, icon_rect.top() + 31)
        mountain.lineTo(icon_rect.left() + 38, icon_rect.top() + 41)
        mountain.lineTo(icon_rect.left() + 47, icon_rect.top() + 31)
        mountain.lineTo(icon_rect.right() - 11, icon_rect.bottom() - 11)
        mountain.closeSubpath()
        painter.setBrush(qcolor(ACCENT, 70))
        painter.drawPath(mountain)

        painter.setPen(QColor(TEXT))
        painter.setFont(make_font(16, QFont.Weight.DemiBold))
        painter.drawText(
            QRectF(0, center.y() + 26, self.width(), 28),
            int(Qt.AlignmentFlag.AlignCenter),
            "还没有图片",
        )
        painter.setPen(qcolor(MUTED))
        painter.setFont(make_font(12))
        painter.drawText(
            QRectF(20, center.y() + 58, self.width() - 40, 40),
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
            "把图片放进 original_images/ 后点击「刷新」",
        )

    @staticmethod
    def _paint_rect_overlay(painter: QPainter, rect: QRectF) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor(DANGER, 52))
        painter.drawRoundedRect(rect, 5, 5)
        pen = QPen(qcolor("#FFD8DE"), 1.5, Qt.PenStyle.DashLine)
        pen.setDashPattern([4, 3])
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 5, 5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(qcolor("#FFF8FA", 220))
        corner = 2.6
        for x, y in (
            (rect.left(), rect.top()),
            (rect.right(), rect.top()),
            (rect.left(), rect.bottom()),
            (rect.right(), rect.bottom()),
        ):
            painter.drawEllipse(QPointF(x, y), corner, corner)


class ExportWorker(QThread):
    """Process a snapshot of images on a worker thread."""

    progress = pyqtSignal(int, int, str)

    def __init__(
        self,
        files: list[Path],
        output_dir: Path,
        tolerance: int,
        custom_ranges: list[RGBRange] | None,
        extra_color_ranges: list[RGBRange],
        remove_rect: NormalizedRect | None,
    ) -> None:
        super().__init__()
        self.files = list(files)
        self.output_dir = output_dir
        self.tolerance = tolerance
        self.custom_ranges = custom_ranges
        self.extra_color_ranges = list(extra_color_ranges)
        self.remove_rect = remove_rect
        self.successes = 0
        self.failures = 0
        self.errors: list[str] = []
        self.total = len(self.files)

    def run(self) -> None:
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.failures = self.total
            self.errors.append(f"无法创建输出目录：{exc}")
            return

        for index, path in enumerate(self.files, 1):
            try:
                with Image.open(path) as source:
                    result = remove_background(
                        source,
                        tolerance=self.tolerance,
                        custom_ranges=self.custom_ranges,
                        extra_color_ranges=self.extra_color_ranges,
                        remove_rect=self.remove_rect,
                    )
                result.save(
                    self.output_dir / f"{path.stem}_transparent.png",
                    format="PNG",
                    optimize=True,
                )
                self.successes += 1
            except Exception as exc:  # noqa: BLE001 - report each failed file
                self.failures += 1
                self.errors.append(f"{path.name}: {exc}")
            self.progress.emit(index, self.total, path.name)


class BackgroundRemoverWindow(QWidget):
    """Main window of the background-removal studio."""

    def __init__(
        self,
        input_dir: Path = DEFAULT_INPUT_DIR,
        output_dir: Path = DEFAULT_OUTPUT_DIR,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._input_dir = Path(input_dir)
        self._output_dir = Path(output_dir)
        self._image_paths: list[Path] = []
        self._current_index = -1
        self._current_source: Image.Image | None = None
        self._source_qimage: QImage | None = None
        self._result_qimage: QImage | None = None
        self._extra_colors: list[tuple[int, int, int]] = []
        self._tolerance = DEFAULT_TOLERANCE
        self._use_custom_ranges = True
        self._use_remove_rect = True
        self._remove_rect = DEFAULT_REMOVE_RECT
        self._tool_mode = "browse"
        self._busy = False
        self._worker: ExportWorker | None = None

        try:
            self._input_dir.mkdir(parents=True, exist_ok=True)
            self._output_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

        self.setWindowTitle("四角抠图工具 · Background Remover")
        self.resize(1220, 760)
        self.setMinimumSize(1020, 620)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(90)
        self._preview_timer.timeout.connect(self._update_preview)

        self._build_ui()
        self._connect_signals()
        self._update_rect_label()
        self._refresh_extra_color_list()
        self._refresh_images()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        background = QLinearGradient(0, 0, self.width(), self.height())
        background.setColorAt(0.0, QColor(BG_TOP))
        background.setColorAt(0.58, QColor("#1D1628"))
        background.setColorAt(1.0, QColor(BG_BOTTOM))
        painter.fillRect(self.rect(), background)

        top_glow = QRadialGradient(
            QPointF(self.width() * 0.88, self.height() * 0.06),
            self.width() * 0.48,
        )
        top_glow.setColorAt(0.0, qcolor(ACCENT_2, 48))
        top_glow.setColorAt(1.0, qcolor(ACCENT_2, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(top_glow)
        painter.drawEllipse(
            QPointF(self.width() * 0.88, self.height() * 0.06),
            self.width() * 0.48,
            self.width() * 0.48,
        )

        bottom_glow = QRadialGradient(
            QPointF(self.width() * 0.06, self.height() * 0.96),
            self.width() * 0.42,
        )
        bottom_glow.setColorAt(0.0, qcolor(ACCENT, 38))
        bottom_glow.setColorAt(1.0, qcolor(ACCENT, 0))
        painter.setBrush(bottom_glow)
        painter.drawEllipse(
            QPointF(self.width() * 0.06, self.height() * 0.96),
            self.width() * 0.42,
            self.width() * 0.42,
        )

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(13)
        root.addLayout(self._build_header())

        body = QHBoxLayout()
        body.setSpacing(13)
        self._left_card = self._build_left_card()
        self._center_card = self._build_center_card()
        self._right_scroll = self._build_right_panel()
        body.addWidget(self._left_card, 0)
        body.addWidget(self._center_card, 1)
        body.addWidget(self._right_scroll, 0)
        root.addLayout(body, 1)

        root.addWidget(self._build_footer())

    def _build_header(self) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setSpacing(12)
        mark = QFrame()
        mark.setFixedSize(5, 44)
        mark.setStyleSheet(
            "QFrame {"
            " border: none;"
            " border-radius: 2px;"
            " background-color: qlineargradient("
            " x1: 0, y1: 0, x2: 0, y2: 1,"
            f" stop: 0 {ACCENT}, stop: 1 {ACCENT_2});"
            "}"
        )
        layout.addWidget(mark)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)
        title = label("四角抠图工具")
        title.setFont(make_font(23, QFont.Weight.Bold, letter_spacing=0.3))
        subtitle = label(
            "四角 RGB 区间 + 自定义颜色范围 + 矩形移除 · 批量导出透明 PNG",
            "muted",
        )
        text_layout.addWidget(title)
        text_layout.addWidget(subtitle)
        layout.addLayout(text_layout)
        layout.addStretch(1)
        layout.addWidget(label("纯本地处理 · 无需联网", "tiny"), 0, Qt.AlignmentFlag.AlignBottom)
        return layout

    def _build_left_card(self) -> QFrame:
        frame = card()
        frame.setFixedWidth(238)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(14, 13, 14, 12)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(label("原图", "sectionTitle"))
        header.addStretch(1)
        self._image_count_label = label("0 张", "muted")
        header.addWidget(self._image_count_label)
        layout.addLayout(header)

        path_label = label(self._input_dir.name, "tiny")
        path_label.setToolTip(str(self._input_dir))
        layout.addWidget(path_label)

        self._image_list = QListWidget()
        self._image_list.setIconSize(QSize(58, 58))
        self._image_list.setSpacing(3)
        self._image_list.setWordWrap(True)
        self._image_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._image_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self._image_list, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(7)
        self._refresh_button = button("刷新", "secondary")
        self._refresh_button.setToolTip("重新读取 original_images 文件夹")
        self._open_input_button = button("打开目录", "ghost")
        self._open_input_button.setToolTip(f"在文件管理器中打开：{self._input_dir}")
        buttons.addWidget(self._refresh_button, 1)
        buttons.addWidget(self._open_input_button)
        layout.addLayout(buttons)
        return frame

    def _build_center_card(self) -> QFrame:
        frame = card()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(14, 13, 14, 13)
        layout.setSpacing(9)

        header = QHBoxLayout()
        header.addWidget(label("预览", "sectionTitle"))
        header.addStretch(1)
        self._file_info_label = label("未选择图片", "muted")
        header.addWidget(self._file_info_label)
        layout.addLayout(header)

        toolbar = QFrame()
        toolbar.setProperty("variant", "navBar")
        toolbar_layout = QHBoxLayout(toolbar)
        toolbar_layout.setContentsMargins(4, 4, 4, 4)
        toolbar_layout.setSpacing(3)

        self._view_group = QButtonGroup(self)
        self._view_group.setExclusive(True)
        self._view_original_button = button("原图", "nav", checkable=True)
        self._view_result_button = button("结果", "nav", checkable=True)
        self._view_result_button.setChecked(True)
        self._view_group.addButton(self._view_original_button)
        self._view_group.addButton(self._view_result_button)
        toolbar_layout.addWidget(self._view_original_button)
        toolbar_layout.addWidget(self._view_result_button)
        toolbar_layout.addStretch(1)

        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        self._browse_button = button("浏览", "nav", checkable=True)
        self._pick_button = button("吸管取色", "nav", checkable=True)
        self._rect_button = button("框选移除", "nav", checkable=True)
        self._browse_button.setChecked(True)
        self._tool_group.addButton(self._browse_button)
        self._tool_group.addButton(self._pick_button)
        self._tool_group.addButton(self._rect_button)
        toolbar_layout.addWidget(self._browse_button)
        toolbar_layout.addWidget(self._pick_button)
        toolbar_layout.addWidget(self._rect_button)
        layout.addWidget(toolbar)

        self.canvas = PreviewCanvas()
        layout.addWidget(self.canvas, 1)

        status_row = QHBoxLayout()
        status_row.setSpacing(6)
        self._preview_status_label = label("浏览模式", "tiny")
        self._preview_status_label.setMinimumHeight(26)
        self._preview_status_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        status_row.addWidget(self._preview_status_label, 1)

        self._zoom_out_button = button("−", "icon")
        self._zoom_out_button.setFixedSize(26, 26)
        self._zoom_out_button.setToolTip("缩小预览（也可以直接滚动鼠标滚轮）")
        status_row.addWidget(self._zoom_out_button)
        self._zoom_label = label("—", "tiny")
        self._zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._zoom_label.setFixedWidth(48)
        self._zoom_label.setToolTip("相对于「适应窗口」的放大倍数")
        status_row.addWidget(self._zoom_label)
        self._zoom_in_button = button("＋", "icon")
        self._zoom_in_button.setFixedSize(26, 26)
        self._zoom_in_button.setToolTip("放大预览（也可以直接滚动鼠标滚轮）")
        status_row.addWidget(self._zoom_in_button)
        self._fit_button = button("适应", "chip")
        self._fit_button.setFixedHeight(26)
        self._fit_button.setToolTip("恢复到适应窗口的缩放比例")
        status_row.addWidget(self._fit_button)
        layout.addLayout(status_row)
        return frame

    def _build_right_panel(self) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setFixedWidth(336)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 4, 4)
        layout.setSpacing(10)

        layout.addWidget(self._build_tolerance_card())
        layout.addWidget(self._build_extra_colors_card())
        layout.addWidget(self._build_rect_card())
        layout.addWidget(self._build_custom_ranges_card())
        layout.addStretch(1)
        return scroll

    def _build_tolerance_card(self) -> QFrame:
        frame, layout = self._settings_card("四角颜色容差")
        layout.addWidget(
            label(
                "四角像素的 RGB 区间向外扩展的数值，同时也是吸管取色的容差。",
                "tiny",
                wrap=True,
            )
        )
        row = QHBoxLayout()
        row.setSpacing(8)
        self._tolerance_slider = QSlider(Qt.Orientation.Horizontal)
        self._tolerance_slider.setRange(0, 255)
        self._tolerance_slider.setValue(DEFAULT_TOLERANCE)
        self._tolerance_slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tolerance_spin = self._make_spin(DEFAULT_TOLERANCE, 0, 255, 52)
        self._tolerance_spin.setToolTip("四角区间每侧扩展值（0–255）")
        row.addWidget(self._tolerance_slider, 1)
        row.addWidget(self._tolerance_spin)
        layout.addLayout(row)
        layout.addWidget(
            label(
                f"默认 {DEFAULT_TOLERANCE}：每通道最小值减 {DEFAULT_TOLERANCE}，最大值加 {DEFAULT_TOLERANCE}。",
                "tiny",
                wrap=True,
            )
        )
        return frame

    def _build_custom_ranges_card(self) -> QFrame:
        frame, layout = self._settings_card("代码内置自定义范围")
        toggle_row, self._custom_toggle = self._toggle_row(
            "启用自定义范围",
            "来自 background_remover.py 中的 CUSTOM_COLOR_RANGES",
            True,
        )
        layout.addWidget(toggle_row)

        if CUSTOM_COLOR_RANGES:
            for rule in CUSTOM_COLOR_RANGES:
                rule_label = label(f"• {rule.describe()}", "tiny", wrap=True)
                rule_label.setToolTip(rule.name)
                layout.addWidget(rule_label)
        else:
            layout.addWidget(label("CUSTOM_COLOR_RANGES 中目前没有规则。", "tiny", wrap=True))

        layout.addWidget(
            label(
                "直接在 background_remover.py 的列表里增删范围；内置示例会移除大部分绿色背景（含阴影与边缘）。",
                "tiny",
                wrap=True,
            )
        )
        return frame

    def _build_extra_colors_card(self) -> QFrame:
        frame, layout = self._settings_card("额外移除颜色")
        buttons = QHBoxLayout()
        buttons.setSpacing(7)
        self._pick_color_button = button("吸管取色", "secondary")
        self._pick_color_button.setToolTip("在预览图上点击任意位置取色")
        self._add_color_button = button("添加颜色…", "secondary")
        buttons.addWidget(self._pick_color_button, 1)
        buttons.addWidget(self._add_color_button, 1)
        layout.addLayout(buttons)

        self._extra_empty_label = label(
            "还没有额外颜色。使用吸管或调色板添加后，会按当前容差移除。",
            "tiny",
            wrap=True,
        )
        layout.addWidget(self._extra_empty_label)

        self._extra_color_list = QListWidget()
        self._extra_color_list.setIconSize(QSize(30, 30))
        self._extra_color_list.setFixedHeight(108)
        self._extra_color_list.setVisible(False)
        layout.addWidget(self._extra_color_list)

        remove_row = QHBoxLayout()
        remove_row.addStretch(1)
        self._remove_color_button = button("移除选中", "ghost")
        self._remove_color_button.setEnabled(False)
        remove_row.addWidget(self._remove_color_button)
        layout.addLayout(remove_row)

        layout.addWidget(
            label(
                "取色器与调色板添加的颜色会按当前容差移除，并应用到所有图片。",
                "tiny",
                wrap=True,
            )
        )
        return frame

    def _build_rect_card(self) -> QFrame:
        frame, layout = self._settings_card("矩形移除")
        toggle_row, self._rect_toggle = self._toggle_row(
            "移除一个矩形区域",
            "矩形内部的全部像素都会变透明（不受颜色限制）",
            True,
        )
        layout.addWidget(toggle_row)

        self._rect_label = label("", "muted", wrap=True)
        layout.addWidget(self._rect_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(7)
        self._select_rect_button = button("框选区域", "secondary")
        self._reset_rect_button = button("重置右下角", "ghost")
        buttons.addWidget(self._select_rect_button, 1)
        buttons.addWidget(self._reset_rect_button)
        layout.addLayout(buttons)

        layout.addWidget(
            label(
                "默认移除右下角的矩形。框选后同一比例会应用到所有图片。",
                "tiny",
                wrap=True,
            )
        )
        return frame

    def _build_footer(self) -> QFrame:
        frame = card()
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(16, 11, 16, 11)
        layout.setSpacing(14)

        title_layout = QVBoxLayout()
        title_layout.setSpacing(2)
        title_layout.addWidget(label("批量导出", "sectionTitle"))
        self._output_label = label(f"输出到 {self._output_dir.name}/", "tiny")
        self._output_label.setToolTip(str(self._output_dir))
        title_layout.addWidget(self._output_label)
        layout.addLayout(title_layout)

        status_layout = QVBoxLayout()
        status_layout.setSpacing(5)
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 1)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setStyleSheet(PROGRESS_STYLE)
        self._progress_bar.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Fixed,
        )
        status_layout.addWidget(self._progress_bar)
        self._export_status_label = label("准备就绪", "muted", wrap=True)
        self._export_status_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred,
        )
        status_layout.addWidget(self._export_status_label)
        layout.addLayout(status_layout, 1)

        self._open_output_button = button("打开输出目录", "ghost")
        layout.addWidget(self._open_output_button)
        self._export_button = button("一键导出全部", "primary")
        self._export_button.setMinimumWidth(176)
        layout.addWidget(self._export_button)
        return frame

    @staticmethod
    def _settings_card(title: str) -> tuple[QFrame, QVBoxLayout]:
        frame = card()
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(14, 12, 14, 13)
        layout.setSpacing(8)
        layout.addWidget(label(title, "sectionTitle"))
        return frame, layout

    @staticmethod
    def _make_spin(value: int, minimum: int, maximum: int, width: int = 52) -> QSpinBox:
        widget = QSpinBox()
        widget.setRange(minimum, maximum)
        widget.setValue(value)
        widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        widget.setKeyboardTracking(False)
        widget.setFixedWidth(width)
        return widget

    @staticmethod
    def _toggle_row(
        title: str,
        description: str,
        checked: bool,
    ) -> tuple[QWidget, ToggleSwitch]:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(10)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)
        text_layout.addWidget(label(title, "settingTitle"))
        text_layout.addWidget(label(description, "settingDescription", wrap=True))
        layout.addLayout(text_layout, 1)
        switch = ToggleSwitch()
        switch.set_checked(checked)
        layout.addWidget(switch, 0, Qt.AlignmentFlag.AlignVCenter)
        return row, switch

    # ------------------------------------------------------------------
    # Signal wiring and control helpers
    # ------------------------------------------------------------------
    def _connect_signals(self) -> None:
        self._image_list.currentRowChanged.connect(self._on_image_row_changed)
        self._refresh_button.clicked.connect(self._refresh_images)
        self._open_input_button.clicked.connect(lambda: self._open_folder(self._input_dir))

        self._view_original_button.clicked.connect(lambda: self._set_view(False))
        self._view_result_button.clicked.connect(lambda: self._set_view(True))
        self._browse_button.clicked.connect(lambda: self._activate_tool("browse"))
        self._pick_button.clicked.connect(lambda: self._activate_tool("pick"))
        self._rect_button.clicked.connect(lambda: self._activate_tool("rect"))
        self._pick_color_button.clicked.connect(lambda: self._activate_tool("pick"))
        self._select_rect_button.clicked.connect(lambda: self._activate_tool("rect"))

        self.canvas.color_picked.connect(self._on_color_picked)
        self.canvas.rect_selected.connect(self._on_rect_selected)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self._zoom_out_button.clicked.connect(lambda checked=False: self.canvas.zoom_out())
        self._zoom_in_button.clicked.connect(lambda checked=False: self.canvas.zoom_in())
        self._fit_button.clicked.connect(lambda checked=False: self.canvas.reset_zoom())

        self._tolerance_slider.valueChanged.connect(self._on_tolerance_slider)
        self._tolerance_spin.valueChanged.connect(self._on_tolerance_spin)
        self._custom_toggle.toggled.connect(self._on_custom_toggled)
        self._rect_toggle.toggled.connect(self._on_rect_toggled)

        self._add_color_button.clicked.connect(self._choose_color)
        self._remove_color_button.clicked.connect(self._remove_selected_color)
        self._extra_color_list.currentRowChanged.connect(
            lambda row: self._remove_color_button.setEnabled(row >= 0)
        )

        self._reset_rect_button.clicked.connect(self._reset_rect)
        self._export_button.clicked.connect(self._export_all)
        self._open_output_button.clicked.connect(lambda: self._open_folder(self._output_dir))
        self._update_zoom_controls()

    def _activate_tool(self, mode: str) -> None:
        if not self.canvas.has_image:
            self._browse_button.setChecked(True)
            return
        self._tool_mode = mode
        buttons = {
            "browse": self._browse_button,
            "pick": self._pick_button,
            "rect": self._rect_button,
        }
        buttons[mode].setChecked(True)
        self.canvas.set_mode(mode)
        if mode == "browse":
            self._set_view_controls_enabled(True)
            self._set_preview_status(BROWSE_HINT)
        elif mode == "pick":
            self._set_view(False)
            self._set_view_controls_enabled(False)
            self._set_preview_status("吸管取色：点击预览图上的颜色（从原图取色）")
        else:
            self._set_view(False)
            self._set_view_controls_enabled(False)
            self._set_preview_status("框选移除：在预览图上拖拽出矩形")

    def _finish_tool(self, status: str) -> None:
        self._tool_mode = "browse"
        self._browse_button.setChecked(True)
        self.canvas.set_mode("browse")
        self._set_view_controls_enabled(True)
        self._set_view(True)
        self._set_preview_status(status)

    def _set_view(self, show_result: bool) -> None:
        if show_result:
            self._view_result_button.setChecked(True)
        else:
            self._view_original_button.setChecked(True)
        self.canvas.set_show_result(show_result)

    def _set_view_controls_enabled(self, enabled: bool) -> None:
        self._view_original_button.setEnabled(enabled and self.canvas.has_image)
        self._view_result_button.setEnabled(enabled and self.canvas.has_image)

    def _set_preview_status(self, text: str) -> None:
        self._preview_status_label.setText(text)
        self._preview_status_label.setToolTip(text)

    def _on_zoom_changed(self, zoom: float) -> None:
        del zoom
        self._update_zoom_controls()

    def _update_zoom_controls(self) -> None:
        has_image = self.canvas.has_image
        zoom = self.canvas.zoom
        self._zoom_label.setText(f"{zoom:.2f}×" if has_image else "—")
        self._zoom_out_button.setEnabled(
            has_image and zoom > PreviewCanvas.MIN_ZOOM + 1e-4
        )
        self._zoom_in_button.setEnabled(
            has_image and zoom < PreviewCanvas.MAX_ZOOM - 1e-4
        )
        self._fit_button.setEnabled(
            has_image and zoom > PreviewCanvas.MIN_ZOOM + 1e-4
        )

    def _set_tool_controls_enabled(self, enabled: bool) -> None:
        for widget in (
            self._browse_button,
            self._pick_button,
            self._rect_button,
            self._pick_color_button,
            self._select_rect_button,
        ):
            widget.setEnabled(enabled)
        self._set_view_controls_enabled(enabled and self._tool_mode == "browse")

    def _on_tolerance_slider(self, value: int) -> None:
        self._tolerance_spin.blockSignals(True)
        self._tolerance_spin.setValue(value)
        self._tolerance_spin.blockSignals(False)
        self._tolerance = value
        self._schedule_preview()

    def _on_tolerance_spin(self, value: int) -> None:
        self._tolerance_slider.blockSignals(True)
        self._tolerance_slider.setValue(value)
        self._tolerance_slider.blockSignals(False)
        self._tolerance = value
        self._schedule_preview()

    def _on_custom_toggled(self, checked: bool) -> None:
        self._use_custom_ranges = bool(checked)
        self._schedule_preview()

    def _on_rect_toggled(self, checked: bool) -> None:
        self._use_remove_rect = bool(checked)
        self._update_rect_label()
        self.canvas.set_overlay_rect(self._remove_rect if self._use_remove_rect else None)
        self._schedule_preview()

    # ------------------------------------------------------------------
    # Image list and preview
    # ------------------------------------------------------------------
    def _refresh_images(self) -> None:
        if self._busy:
            return
        current_path = (
            self._image_paths[self._current_index]
            if 0 <= self._current_index < len(self._image_paths)
            else None
        )
        self._preview_timer.stop()
        self._image_paths = _list_images(self._input_dir)

        self._image_list.blockSignals(True)
        self._image_list.clear()
        for path in self._image_paths:
            item = QListWidgetItem(_make_thumbnail_icon(path), path.name)
            item.setToolTip(str(path))
            self._image_list.addItem(item)
        self._image_list.blockSignals(False)

        self._image_count_label.setText(f"{len(self._image_paths)} 张")
        if not self._image_paths:
            self._current_index = -1
            self._on_image_row_changed(-1)
            self._update_export_button()
            return

        if current_path in self._image_paths:
            target_row = self._image_paths.index(current_path)
        else:
            target_row = 0
        self._image_list.blockSignals(True)
        self._image_list.setCurrentRow(target_row)
        self._image_list.blockSignals(False)
        self._on_image_row_changed(target_row)
        self._update_export_button()

    def _on_image_row_changed(self, row: int) -> None:
        self._current_index = row
        self._load_current_image()

    def _load_current_image(self) -> None:
        self._preview_timer.stop()
        self._activate_tool("browse")
        if not (0 <= self._current_index < len(self._image_paths)):
            self._current_source = None
            self._source_qimage = None
            self._result_qimage = None
            self.canvas.set_images(None, None)
            self._file_info_label.setText("未选择图片")
            self._set_tool_controls_enabled(False)
            self._set_preview_status("还没有图片 · 将图片放进 original_images 后点击刷新")
            self._update_export_button()
            return

        path = self._image_paths[self._current_index]
        try:
            with Image.open(path) as image:
                self._current_source = image.convert("RGBA")
        except Exception as exc:  # noqa: BLE001 - show the broken file instead of crashing
            self._current_source = None
            self._source_qimage = None
            self._result_qimage = None
            self.canvas.set_images(None, None)
            self._file_info_label.setText(path.name)
            self._set_tool_controls_enabled(False)
            self._set_preview_status(f"无法读取图片：{exc}")
            self._update_export_button()
            return

        self._source_qimage = pil_to_qimage(self._current_source)
        self._result_qimage = None
        self.canvas.set_images(self._source_qimage, None)
        self.canvas.set_overlay_rect(self._remove_rect if self._use_remove_rect else None)
        self._file_info_label.setText(
            f"{path.name} · {self._current_source.width} × {self._current_source.height}"
        )
        self._set_tool_controls_enabled(True)
        self._set_view(True)
        self._set_preview_status(BROWSE_HINT)
        self._update_preview()
        self._update_export_button()

    def _schedule_preview(self) -> None:
        if self._current_source is not None:
            self._preview_timer.start()

    def _extra_color_ranges(self) -> list[RGBRange]:
        return [
            RGBRange.from_color(rgb, self._tolerance)
            for rgb in self._extra_colors
        ]

    def _update_preview(self) -> None:
        self._preview_timer.stop()
        if self._current_source is None:
            return
        try:
            result = remove_background(
                self._current_source,
                tolerance=self._tolerance,
                custom_ranges=None if self._use_custom_ranges else [],
                extra_color_ranges=self._extra_color_ranges(),
                remove_rect=self._remove_rect if self._use_remove_rect else None,
            )
        except Exception as exc:  # noqa: BLE001 - show the preview error
            self._result_qimage = None
            self.canvas.set_images(self._source_qimage, None)
            self._set_preview_status(f"预览失败：{exc}")
            return
        self._result_qimage = pil_to_qimage(result)
        self.canvas.set_images(self._source_qimage, self._result_qimage)

    # ------------------------------------------------------------------
    # Eyedropper, palette colors and rectangle
    # ------------------------------------------------------------------
    def _on_color_picked(self, color: QColor) -> None:
        rgb = (color.red(), color.green(), color.blue())
        added = self._add_extra_color(rgb)
        self._finish_tool(
            f"已添加颜色 RGB({rgb[0]}, {rgb[1]}, {rgb[2]})"
            if added
            else f"颜色 RGB({rgb[0]}, {rgb[1]}, {rgb[2]}) 已在列表中"
        )
        if added:
            self._schedule_preview()

    def _choose_color(self) -> None:
        initial = QColor(*self._extra_colors[-1]) if self._extra_colors else QColor(ACCENT)
        color = QColorDialog.getColor(initial, self, "选择要额外移除的颜色")
        if not color.isValid():
            return
        rgb = (color.red(), color.green(), color.blue())
        added = self._add_extra_color(rgb)
        if added:
            self._finish_tool(f"已添加颜色 RGB({rgb[0]}, {rgb[1]}, {rgb[2]})")
            self._schedule_preview()
        else:
            self._set_preview_status(f"颜色 RGB({rgb[0]}, {rgb[1]}, {rgb[2]}) 已在列表中")

    def _add_extra_color(self, rgb: tuple[int, int, int]) -> bool:
        if rgb in self._extra_colors:
            return False
        self._extra_colors.append(rgb)
        self._refresh_extra_color_list()
        return True

    def _refresh_extra_color_list(self) -> None:
        self._extra_color_list.blockSignals(True)
        self._extra_color_list.clear()
        for rgb in self._extra_colors:
            item = QListWidgetItem(
                _make_swatch_icon(rgb),
                f"RGB({rgb[0]}, {rgb[1]}, {rgb[2]})  #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}",
            )
            self._extra_color_list.addItem(item)
        self._extra_color_list.blockSignals(False)
        has_colors = bool(self._extra_colors)
        self._extra_color_list.setVisible(has_colors)
        self._extra_empty_label.setVisible(not has_colors)
        self._remove_color_button.setEnabled(False)

    def _remove_selected_color(self) -> None:
        row = self._extra_color_list.currentRow()
        if not 0 <= row < len(self._extra_colors):
            return
        removed = self._extra_colors.pop(row)
        self._refresh_extra_color_list()
        self._set_preview_status(f"已移除颜色 RGB({removed[0]}, {removed[1]}, {removed[2]})")
        self._schedule_preview()

    def _on_rect_selected(self, left: float, top: float, right: float, bottom: float) -> None:
        try:
            rect = NormalizedRect(left, top, right, bottom)
        except (TypeError, ValueError):
            return
        self._remove_rect = rect
        self._use_remove_rect = True
        self._rect_toggle.set_checked(True)
        self._update_rect_label()
        self.canvas.set_overlay_rect(rect)
        self._finish_tool("已更新矩形移除区域")
        self._schedule_preview()

    def _reset_rect(self) -> None:
        self._remove_rect = DEFAULT_REMOVE_RECT
        self._use_remove_rect = True
        self._rect_toggle.set_checked(True)
        self._update_rect_label()
        self.canvas.set_overlay_rect(self._remove_rect)
        self._set_preview_status("已重置为右下角默认矩形")
        self._schedule_preview()

    def _update_rect_label(self) -> None:
        suffix = "" if self._use_remove_rect else "（已关闭）"
        self._rect_label.setText(
            f"当前区域：{self._remove_rect.describe_percent()}{suffix}"
        )
        self._rect_label.setToolTip("该归一化矩形会应用到所有图片")

    # ------------------------------------------------------------------
    # Export and folder helpers
    # ------------------------------------------------------------------
    def _update_export_button(self) -> None:
        count = len(self._image_paths)
        self._export_button.setText(
            f"一键导出全部（{count} 张）" if count else "暂无可导出图片"
        )
        self._export_button.setEnabled(count > 0 and not self._busy)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._left_card.setEnabled(not busy)
        self._center_card.setEnabled(not busy)
        self._right_scroll.setEnabled(not busy)
        self._open_output_button.setEnabled(not busy)
        self._update_export_button()

    def _export_all(self) -> None:
        if self._busy or not self._image_paths:
            return
        self._preview_timer.stop()
        worker = ExportWorker(
            files=list(self._image_paths),
            output_dir=self._output_dir,
            tolerance=self._tolerance,
            custom_ranges=None if self._use_custom_ranges else [],
            extra_color_ranges=self._extra_color_ranges(),
            remove_rect=self._remove_rect if self._use_remove_rect else None,
        )
        worker.progress.connect(self._on_export_progress)
        worker.finished.connect(self._on_export_finished)
        self._worker = worker
        self._set_busy(True)
        self._progress_bar.setRange(0, max(1, worker.total))
        self._progress_bar.setValue(0)
        self._export_status_label.setText(f"正在导出 0 / {worker.total}…")
        worker.start()

    def _on_export_progress(self, done: int, total: int, name: str) -> None:
        self._progress_bar.setRange(0, max(1, total))
        self._progress_bar.setValue(done)
        self._export_status_label.setText(f"正在导出 {done} / {total} · {name}")

    def _on_export_finished(self) -> None:
        worker = self._worker
        if worker is None:
            return
        self._worker = None
        successes = worker.successes
        failures = worker.failures
        errors = list(worker.errors)
        total = worker.total
        worker.deleteLater()
        self._progress_bar.setRange(0, max(1, total))
        self._progress_bar.setValue(max(0, total - failures))
        self._set_busy(False)
        self._export_status_label.setText(
            f"导出完成：{successes} 张成功，{failures} 张失败 → {self._output_dir.name}/"
        )
        if errors:
            alert(self, "部分图片导出失败", "\n".join(errors), critical=True)

    def _open_folder(self, path: Path) -> None:
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            alert(self, "无法打开文件夹", str(exc), critical=True)
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def closeEvent(self, event) -> None:
        if self._busy:
            self._export_status_label.setText("正在导出，请等待完成后再关闭窗口。")
            event.ignore()
            return
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self._tool_mode != "browse":
            self._activate_tool("browse")
            event.accept()
            return
        super().keyPressEvent(event)


def main() -> int:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
        app.setOrganizationName("MochiPet")
        app.setApplicationName("BackgroundRemover")
    apply_theme(app)

    window = BackgroundRemoverWindow(DEFAULT_INPUT_DIR, DEFAULT_OUTPUT_DIR)
    screen = QApplication.primaryScreen()
    if screen is not None:
        available = screen.availableGeometry()
        window.resize(
            min(1220, max(1020, available.width() - 80)),
            min(760, max(620, available.height() - 80)),
        )
        window.move(
            available.center().x() - window.width() // 2,
            available.center().y() - window.height() // 2,
        )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
