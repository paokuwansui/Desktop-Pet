"""Content pages for the companion panel."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .assets import (
    DEFAULT_ACTION_INTERVAL_SECONDS,
    DEFAULT_INERTIA_LOSS,
    MAX_ACTION_INTERVAL_SECONDS,
    MAX_INERTIA_LOSS,
    MIN_ACTION_INTERVAL_SECONDS,
    MIN_INERTIA_LOSS,
    Character,
)
from .services import (
    format_compact_seconds,
    format_countdown,
    format_stopwatch,
)
from .theme import (
    ACCENT,
    ACCENT_2,
    ACCENT_3,
    CORAL,
    GOLD,
    TEXT,
    make_font,
)
from .widgets import (
    AnalogClock,
    AvatarWidget,
    DropletTracker,
    MeterBar,
    RingProgress,
    ToggleSwitch,
    card,
)

PHASE_INFO = {
    "focus": {
        "badge": "专注",
        "badge_running": "专注中",
        "subtitle": "专注时间",
        "start": ACCENT,
        "end": ACCENT_2,
    },
    "short_break": {
        "badge": "短休息",
        "badge_running": "休息中",
        "subtitle": "短休息",
        "start": ACCENT_3,
        "end": "#67C8C9",
    },
    "long_break": {
        "badge": "长休息",
        "badge_running": "休息中",
        "subtitle": "长休息",
        "start": GOLD,
        "end": "#FF9D7F",
    },
}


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


def spinbox(value: int, minimum: int, maximum: int, *, width: int = 52) -> QSpinBox:
    widget = QSpinBox()
    widget.setRange(minimum, maximum)
    widget.setValue(value)
    widget.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
    widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
    widget.setKeyboardTracking(False)
    widget.setFixedWidth(width)
    return widget


def _set_quietly(widget, value, attribute: str = "value") -> None:
    signals_were_blocked = widget.blockSignals(True)
    getattr(widget, "set" + attribute[0].upper() + attribute[1:])(value)
    widget.blockSignals(signals_were_blocked)


def _rgba(hex_color: str, alpha_percent: int) -> str:
    color = QColor(hex_color)
    return f"rgba({color.red()}, {color.green()}, {color.blue()}, {alpha_percent}%)"


class StatCard(QFrame):
    def __init__(self, title: str, accent: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("variant", "statCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 9, 13, 11)
        layout.setSpacing(2)

        title_row = QHBoxLayout()
        title_row.setSpacing(5)
        dot = QLabel("●")
        dot.setStyleSheet(f"color: {accent}; font-size: 8px;")
        title_row.addWidget(dot)
        title_row.addWidget(label(title, "statLabel"))
        title_row.addStretch(1)
        layout.addLayout(title_row)

        self._value = QLabel("—")
        self._value.setObjectName("statValue")
        self._value.setStyleSheet(f"color: {accent};")
        layout.addWidget(self._value)
        self.setMinimumHeight(66)

    def set_value(self, text: str) -> None:
        self._value.setText(text)


class SliderRow(QWidget):
    value_changed = pyqtSignal(int)

    def __init__(
        self,
        title: str,
        minimum: int,
        maximum: int,
        value: int,
        formatter: Callable[[int], str],
        parent: QWidget | None = None,
        *,
        logarithmic: bool = False,
    ) -> None:
        super().__init__(parent)
        self._formatter = formatter
        self._minimum = minimum
        self._maximum = maximum
        self._logarithmic = logarithmic
        self._current_value = max(minimum, min(maximum, value))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        top = QHBoxLayout()
        top.addWidget(label(title, "settingTitle"))
        top.addStretch(1)
        self._value_label = label("", "settingValue")
        top.addWidget(self._value_label)
        layout.addLayout(top)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        if logarithmic:
            self.slider.setRange(0, 1000)
            self.slider.setValue(self._position_for_value(value))
        else:
            self.slider.setRange(minimum, maximum)
            self.slider.setValue(value)
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slider.valueChanged.connect(self._on_value_changed)
        layout.addWidget(self.slider)
        self._update_label(self._current_value)

    def _value_for_position(self, position: int) -> int:
        if not self._logarithmic:
            return position
        ratio = self._maximum / self._minimum
        value = self._minimum * (ratio ** (position / 1000.0))
        return max(self._minimum, min(self._maximum, round(value)))

    def _position_for_value(self, value: int) -> int:
        if not self._logarithmic:
            return value
        value = max(self._minimum, min(self._maximum, value))
        ratio = self._maximum / self._minimum
        if ratio <= 1:
            return 0
        position = round(1000 * math.log(value / self._minimum) / math.log(ratio))
        return max(0, min(1000, position))

    def _on_value_changed(self, position: int) -> None:
        value = self._value_for_position(position)
        if value == self._current_value:
            return
        self._current_value = value
        self._update_label(value)
        self.value_changed.emit(value)

    def _update_label(self, value: int) -> None:
        self._value_label.setText(self._formatter(value))

    def set_value(self, value: int) -> None:
        value = max(self._minimum, min(self._maximum, value))
        signals_were_blocked = self.slider.blockSignals(True)
        self.slider.setValue(self._position_for_value(value))
        self.slider.blockSignals(signals_were_blocked)
        self._current_value = value
        self._update_label(value)


class ToggleRow(QWidget):
    toggled = pyqtSignal(bool)

    def __init__(
        self,
        title: str,
        description: str,
        checked: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(12)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(1)
        text_layout.addWidget(label(title, "settingTitle"))
        text_layout.addWidget(label(description, "settingDescription", wrap=True))
        layout.addLayout(text_layout, 1)

        self.switch = ToggleSwitch()
        self.switch.setChecked(checked)
        self.switch.toggled.connect(self.toggled.emit)
        layout.addWidget(self.switch, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_checked(self, checked: bool) -> None:
        self.switch.set_checked(checked)


class TodayPage(QWidget):
    speak_requested = pyqtSignal()
    feed_requested = pyqtSignal()
    quick_focus_requested = pyqtSignal()
    quick_drink_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._character: Character | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        clock_card = card("card")
        clock_layout = QHBoxLayout(clock_card)
        clock_layout.setContentsMargins(18, 13, 18, 13)
        clock_layout.setSpacing(16)
        self.clock = AnalogClock(124)
        clock_layout.addWidget(self.clock)

        clock_text = QVBoxLayout()
        clock_text.setSpacing(0)
        clock_text.addStretch(1)
        self.time_label = label("--:--", "bigDigits")
        self.date_label = label("", "muted")
        self.greeting_label = label("", "tiny")
        clock_text.addWidget(self.time_label)
        clock_text.addWidget(self.date_label)
        clock_text.addWidget(self.greeting_label)
        clock_text.addStretch(1)
        clock_layout.addLayout(clock_text, 1)
        layout.addWidget(clock_card)

        stats_layout = QHBoxLayout()
        stats_layout.setSpacing(9)
        self.focus_stat = StatCard("今日专注", ACCENT)
        self.water_stat = StatCard("今日饮水", ACCENT_3)
        self.interaction_stat = StatCard("互动", GOLD)
        stats_layout.addWidget(self.focus_stat, 1)
        stats_layout.addWidget(self.water_stat, 1)
        stats_layout.addWidget(self.interaction_stat, 1)
        layout.addLayout(stats_layout)

        pet_card = card("card")
        pet_layout = QVBoxLayout(pet_card)
        pet_layout.setContentsMargins(15, 11, 13, 11)
        pet_layout.setSpacing(7)

        pet_top = QHBoxLayout()
        pet_top.setSpacing(12)
        self.avatar = AvatarWidget(64)
        self.avatar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        pet_top.addWidget(self.avatar)

        pet_text = QVBoxLayout()
        pet_text.setSpacing(2)
        self.pet_name = label("", "sectionTitle")
        self.pet_title = label("", "tiny")
        self.phrase_preview = label("", "speechPreview", wrap=True)
        self.phrase_preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        pet_text.addWidget(self.pet_name)
        pet_text.addWidget(self.pet_title)
        pet_text.addWidget(self.phrase_preview)
        pet_top.addLayout(pet_text, 1)

        pet_buttons = QVBoxLayout()
        pet_buttons.setSpacing(5)
        self.speak_button = button("说句话", "chip")
        self.speak_button.setToolTip("让桌宠随便说一句话")
        self.speak_button.clicked.connect(self.speak_requested.emit)
        self.feed_button = button("喂食", "chip")
        self.feed_button.setToolTip("喂一点小点心，增加饱食度和心情值")
        self.feed_button.clicked.connect(self.feed_requested.emit)
        pet_buttons.addWidget(self.speak_button)
        pet_buttons.addWidget(self.feed_button)
        pet_top.addLayout(pet_buttons)
        pet_layout.addLayout(pet_top)

        vitals = QHBoxLayout()
        vitals.setSpacing(14)
        self.mood_bar = MeterBar("心情值", "heart", ACCENT, ACCENT_2)
        self.fullness_bar = MeterBar("饱食度", "food", GOLD, CORAL)
        vitals.addWidget(self.mood_bar, 1)
        vitals.addWidget(self.fullness_bar, 1)
        pet_layout.addLayout(vitals)
        layout.addWidget(pet_card)

        quick_layout = QHBoxLayout()
        quick_layout.setSpacing(9)
        self.focus_button = button("开始专注", "primary")
        self.focus_button.clicked.connect(self.quick_focus_requested.emit)
        self.drink_button = button("喝杯水", "secondary")
        self.drink_button.clicked.connect(self.quick_drink_requested.emit)
        quick_layout.addWidget(self.focus_button, 1)
        quick_layout.addWidget(self.drink_button, 1)
        layout.addLayout(quick_layout)
        layout.addStretch(1)

    def set_character(self, character: Character, avatar: QPixmap) -> None:
        self._character = character
        self.avatar.set_avatar(avatar, character.accent)
        self.pet_name.setText(character.name)
        self.pet_title.setText(character.title or "桌面陪伴中")
        self.phrase_preview.setText(character.greeting)

    def set_vitals(self, mood: float, fullness: float) -> None:
        self.mood_bar.set_state(mood / 100.0, f"{mood:.0f}")
        self.fullness_bar.set_state(fullness / 100.0, f"{fullness:.0f}")

    def set_preview_phrase(self, text: str) -> None:
        self.phrase_preview.setText(text)

    def update_clock(self, now: datetime) -> None:
        self.clock.set_time(now.hour, now.minute, now.second + now.microsecond / 1_000_000)
        self.time_label.setText(now.strftime("%H:%M"))
        weekday = "一二三四五六日"[now.weekday()]
        self.date_label.setText(f"{now.year}年{now.month}月{now.day}日 · 星期{weekday}")
        if now.hour < 5:
            greeting = "夜深了，记得早点休息"
        elif now.hour < 11:
            greeting = "早上好呀"
        elif now.hour < 13:
            greeting = "中午好呀"
        elif now.hour < 18:
            greeting = "下午好呀"
        else:
            greeting = "晚上好呀"
        if self._character is not None:
            self.greeting_label.setText(f"{greeting}，{self._character.name} 在陪你。")
        else:
            self.greeting_label.setText(f"{greeting}。")

    def set_stats(
        self,
        focus_minutes: int,
        water_cups: int,
        water_goal: int,
        interactions: int,
    ) -> None:
        self.focus_stat.set_value(f"{focus_minutes} 分钟")
        self.water_stat.set_value(f"{water_cups} / {water_goal} 杯")
        self.interaction_stat.set_value(f"{interactions} 次")


class FocusPage(QWidget):
    toggle_requested = pyqtSignal()
    reset_requested = pyqtSignal()
    skip_requested = pyqtSignal()
    config_changed = pyqtSignal(int, int, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(label("番茄专注", "pageTitle"))
        header.addStretch(1)
        self.phase_badge = label("专注", "phaseBadge")
        header.addWidget(self.phase_badge)
        layout.addLayout(header)

        self.ring = RingProgress(216)
        layout.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignHCenter)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.start_button = button("开始专注", "primary")
        self.start_button.setMinimumWidth(122)
        self.start_button.clicked.connect(self.toggle_requested.emit)
        self.reset_button = button("重置", "secondary")
        self.reset_button.clicked.connect(self.reset_requested.emit)
        self.skip_button = button("跳过", "ghost")
        self.skip_button.clicked.connect(self.skip_requested.emit)
        controls.addWidget(self.start_button, 1)
        controls.addWidget(self.reset_button)
        controls.addWidget(self.skip_button)
        layout.addLayout(controls)

        progress_row = QHBoxLayout()
        progress_row.setSpacing(8)
        progress_row.addWidget(label("本轮", "muted"))
        self._dots: list[QLabel] = []
        for _ in range(4):
            dot = QLabel("○")
            dot.setStyleSheet("color: #6F617F; font-size: 14px;")
            self._dots.append(dot)
            progress_row.addWidget(dot)
        progress_row.addStretch(1)
        self.today_label = label("", "tiny")
        progress_row.addWidget(self.today_label)
        layout.addLayout(progress_row)

        config_card = card("innerCard")
        config_layout = QHBoxLayout(config_card)
        config_layout.setContentsMargins(12, 9, 12, 9)
        config_layout.setSpacing(6)
        config_layout.addWidget(label("专注", "muted"))
        self.focus_spin = spinbox(25, 1, 180)
        self.focus_spin.valueChanged.connect(self._emit_config)
        config_layout.addWidget(self.focus_spin)
        config_layout.addWidget(label("分", "muted"))
        config_layout.addSpacing(4)
        config_layout.addWidget(label("休息", "muted"))
        self.break_spin = spinbox(5, 1, 60)
        self.break_spin.valueChanged.connect(self._emit_config)
        config_layout.addWidget(self.break_spin)
        config_layout.addWidget(label("分", "muted"))
        config_layout.addStretch(1)
        config_layout.addWidget(label("自动继续", "muted"))
        self.auto_switch = ToggleSwitch()
        self.auto_switch.toggled.connect(self._emit_config)
        config_layout.addWidget(self.auto_switch)
        layout.addWidget(config_card)
        layout.addStretch(1)

    def _emit_config(self, *args) -> None:
        del args
        self.config_changed.emit(
            self.focus_spin.value(),
            self.break_spin.value(),
            self.auto_switch.isChecked(),
        )

    def set_config(
        self,
        focus_minutes: int,
        break_minutes: int,
        auto_start: bool,
        editable: bool,
    ) -> None:
        _set_quietly(self.focus_spin, focus_minutes)
        _set_quietly(self.break_spin, break_minutes)
        self.auto_switch.set_checked(auto_start)
        self.focus_spin.setEnabled(editable)
        self.break_spin.setEnabled(editable)

    def update_state(
        self,
        phase: str,
        remaining: float,
        duration: float,
        running: bool,
        sessions_in_set: int,
        cycles: int,
        today_minutes: int,
        today_sessions: int,
    ) -> None:
        info = PHASE_INFO.get(phase, PHASE_INFO["focus"])
        progress = 1.0 - remaining / duration if duration > 0 else 0.0
        fresh = not running and abs(remaining - duration) < 0.01
        self.ring.set_data(
            progress,
            format_countdown(remaining),
            info["subtitle"],
            info["start"],
            info["end"],
        )
        if running:
            self.start_button.setText("暂停")
        elif phase == "focus":
            self.start_button.setText("开始专注" if fresh else "继续专注")
        else:
            self.start_button.setText("开始休息" if fresh else "继续休息")

        badge_text = info["badge_running"] if running else info["badge"]
        self.phase_badge.setText(badge_text)
        self.phase_badge.setStyleSheet(
            "QLabel#phaseBadge {"
            f" color: {info['start']};"
            f" background-color: {_rgba(info['start'], 17)};"
            "}"
        )

        if len(self._dots) != cycles:
            while len(self._dots) < cycles:
                dot = QLabel("○")
                self._dots.append(dot)
            while len(self._dots) > cycles:
                dot = self._dots.pop()
                dot.deleteLater()
        for index, dot in enumerate(self._dots):
            if index < sessions_in_set:
                dot.setText("●")
                dot.setStyleSheet(f"color: {info['start']}; font-size: 14px;")
            else:
                dot.setText("○")
                dot.setStyleSheet("color: #6F617F; font-size: 14px;")
        self.today_label.setText(f"今日 {today_minutes} 分钟 · {today_sessions} 个番茄")


class HydratePage(QWidget):
    drink_requested = pyqtSignal()
    snooze_requested = pyqtSignal()
    clear_requested = pyqtSignal()
    config_changed = pyqtSignal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.addWidget(label("喝水提醒", "pageTitle"))
        header.addStretch(1)
        self.next_label = label("", "muted")
        header.addWidget(self.next_label)
        layout.addLayout(header)

        self.ring = RingProgress(218)
        layout.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignHCenter)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.drink_button = button("我喝了一杯", "primary")
        self.drink_button.clicked.connect(self.drink_requested.emit)
        self.snooze_button = button("稍后提醒", "secondary")
        self.snooze_button.setToolTip("10 分钟后再提醒我")
        self.snooze_button.clicked.connect(self.snooze_requested.emit)
        controls.addWidget(self.drink_button, 1)
        controls.addWidget(self.snooze_button)
        layout.addLayout(controls)

        config_card = card("innerCard")
        config_layout = QHBoxLayout(config_card)
        config_layout.setContentsMargins(12, 9, 12, 9)
        config_layout.setSpacing(6)
        config_layout.addWidget(label("提醒间隔", "muted"))
        self.interval_spin = spinbox(45, 15, 120, width=50)
        self.interval_spin.setSingleStep(5)
        self.interval_spin.valueChanged.connect(self._emit_config)
        config_layout.addWidget(self.interval_spin)
        config_layout.addWidget(label("分钟", "muted"))
        config_layout.addStretch(1)
        config_layout.addWidget(label("每日目标", "muted"))
        self.goal_spin = spinbox(8, 1, 16, width=46)
        self.goal_spin.valueChanged.connect(self._emit_config)
        config_layout.addWidget(self.goal_spin)
        config_layout.addWidget(label("杯", "muted"))
        layout.addWidget(config_card)

        self.drop_tracker = DropletTracker()
        layout.addWidget(self.drop_tracker)

        clear_row = QHBoxLayout()
        clear_row.addStretch(1)
        self.clear_button = button("清空今日饮水", "chip")
        self.clear_button.setToolTip("清空今天已记录的杯数，并重新开始喝水提醒计时")
        self.clear_button.clicked.connect(self.clear_requested.emit)
        clear_row.addWidget(self.clear_button)
        layout.addLayout(clear_row)
        layout.addStretch(1)

    def _emit_config(self, *args) -> None:
        del args
        self.config_changed.emit(self.interval_spin.value(), self.goal_spin.value())

    def set_config(self, interval_minutes: int, goal_cups: int) -> None:
        _set_quietly(self.interval_spin, interval_minutes)
        _set_quietly(self.goal_spin, goal_cups)

    def update_state(
        self,
        cups: int,
        goal: int,
        remaining: float,
        goal_reached: bool,
    ) -> None:
        self.ring.set_data(
            cups / goal if goal else 0.0,
            f"{cups} / {goal}",
            "目标达成" if goal_reached else "今日饮水",
            ACCENT_3,
            "#63C4E6",
        )
        self.drop_tracker.set_state(cups, goal)
        if goal_reached:
            self.next_label.setText(f"已达成 · 下次提醒 {format_compact_seconds(remaining)}")
        else:
            self.next_label.setText(f"下次提醒 {format_compact_seconds(remaining)}")


class CountdownPane(QWidget):
    toggle_requested = pyqtSignal()
    reset_requested = pyqtSignal()
    duration_changed = pyqtSignal(int)

    PRESETS = (5, 10, 15, 25, 45)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.ring = RingProgress(208)
        layout.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignHCenter)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.start_button = button("开始", "primary")
        self.start_button.clicked.connect(self.toggle_requested.emit)
        self.reset_button = button("重置", "secondary")
        self.reset_button.clicked.connect(self.reset_requested.emit)
        controls.addWidget(self.start_button, 1)
        controls.addWidget(self.reset_button)
        layout.addLayout(controls)

        duration_row = QHBoxLayout()
        duration_row.setSpacing(6)
        duration_row.addWidget(label("时长", "muted"))
        self.duration_spin = spinbox(10, 1, 180, width=50)
        self.duration_spin.valueChanged.connect(self._spin_changed)
        duration_row.addWidget(self.duration_spin)
        duration_row.addWidget(label("分", "muted"))
        duration_row.addSpacing(4)
        self._presets: list[QPushButton] = []
        for minutes in self.PRESETS:
            preset = button(f"{minutes}分", "chip")
            preset.setToolTip(f"{minutes} 分钟倒计时")
            preset.clicked.connect(lambda checked=False, value=minutes: self._choose_preset(value))
            self._presets.append(preset)
            duration_row.addWidget(preset)
        duration_row.addStretch(1)
        layout.addLayout(duration_row)
        layout.addStretch(1)

    def _spin_changed(self, minutes: int) -> None:
        self.duration_changed.emit(minutes * 60)

    def _choose_preset(self, minutes: int) -> None:
        _set_quietly(self.duration_spin, minutes)
        self.duration_changed.emit(minutes * 60)

    def set_duration(self, seconds: int) -> None:
        minutes = max(1, min(180, round(seconds / 60)))
        _set_quietly(self.duration_spin, minutes)

    def update_state(self, remaining: float, duration: float, running: bool) -> None:
        progress = 1.0 - remaining / duration if duration > 0 else 0.0
        finished = remaining <= 0.01
        fresh = abs(remaining - duration) < 0.01
        self.ring.set_data(
            progress,
            format_countdown(remaining),
            "时间到" if finished else "倒计时",
            GOLD,
            CORAL,
        )
        if running:
            self.start_button.setText("暂停")
        elif finished:
            self.start_button.setText("重新开始")
        elif fresh:
            self.start_button.setText("开始")
        else:
            self.start_button.setText("继续")

        controls_enabled = not running
        self.duration_spin.setEnabled(controls_enabled)
        for preset in self._presets:
            preset.setEnabled(controls_enabled)


class StopwatchPane(QWidget):
    toggle_requested = pyqtSignal()
    lap_requested = pyqtSignal()
    reset_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        readout_card = card("innerCard")
        readout_layout = QVBoxLayout(readout_card)
        readout_layout.setContentsMargins(18, 16, 18, 16)
        readout_layout.setSpacing(3)
        caption = label("已用时", "tiny")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        readout_layout.addWidget(caption)
        self.time_label = QLabel("00:00.00")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_label.setFont(make_font(42, QFont.Weight.Bold, mono=True, letter_spacing=1.0))
        self.time_label.setStyleSheet(f"color: {TEXT};")
        readout_layout.addWidget(self.time_label)
        layout.addWidget(readout_card)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.start_button = button("开始", "primary")
        self.start_button.clicked.connect(self.toggle_requested.emit)
        self.lap_button = button("计次", "secondary")
        self.lap_button.setEnabled(False)
        self.lap_button.clicked.connect(self.lap_requested.emit)
        self.reset_button = button("重置", "ghost")
        self.reset_button.clicked.connect(self.reset_requested.emit)
        controls.addWidget(self.start_button, 1)
        controls.addWidget(self.lap_button)
        controls.addWidget(self.reset_button)
        layout.addLayout(controls)

        laps_header = QHBoxLayout()
        laps_header.addWidget(label("计次记录", "sectionTitle"))
        laps_header.addStretch(1)
        layout.addLayout(laps_header)

        self.empty_label = label("还没有计次，开始后再按一次吧。", "tiny")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setMinimumHeight(92)
        layout.addWidget(self.empty_label)

        self.lap_list = QListWidget()
        self.lap_list.setFont(make_font(12, mono=True))
        self.lap_list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.lap_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.lap_list.setMinimumHeight(110)
        self.lap_list.setMaximumHeight(140)
        self.lap_list.setVisible(False)
        layout.addWidget(self.lap_list)
        layout.addStretch(1)

        self._lap_signature: tuple[int, float] | None = None

    def update_state(self, elapsed: float, running: bool, laps: list[float]) -> None:
        self.time_label.setText(format_stopwatch(elapsed))
        if running:
            self.start_button.setText("暂停")
        elif elapsed > 0.004:
            self.start_button.setText("继续")
        else:
            self.start_button.setText("开始")
        self.lap_button.setEnabled(running)

        signature = (len(laps), laps[-1] if laps else 0.0)
        if signature != self._lap_signature:
            self._lap_signature = signature
            self.lap_list.clear()
            for index in range(len(laps) - 1, -1, -1):
                split = laps[index] - (laps[index - 1] if index > 0 else 0.0)
                item = QListWidgetItem(f"第 {index + 1} 圈      {format_stopwatch(split)}")
                self.lap_list.addItem(item)
            has_laps = bool(laps)
            self.empty_label.setVisible(not has_laps)
            self.lap_list.setVisible(has_laps)


class ToolsPage(QWidget):
    countdown_toggle_requested = pyqtSignal()
    countdown_reset_requested = pyqtSignal()
    countdown_duration_changed = pyqtSignal(int)
    stopwatch_toggle_requested = pyqtSignal()
    stopwatch_lap_requested = pyqtSignal()
    stopwatch_reset_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        nav_frame = QFrame()
        nav_frame.setProperty("variant", "navBar")
        nav_layout = QHBoxLayout(nav_frame)
        nav_layout.setContentsMargins(4, 4, 4, 4)
        nav_layout.setSpacing(4)
        self._tabs = QButtonGroup(self)
        self._tabs.setExclusive(True)
        self.timer_tab = button("倒计时", "nav", checkable=True)
        self.stopwatch_tab = button("秒表", "nav", checkable=True)
        self.timer_tab.setChecked(True)
        self._tabs.addButton(self.timer_tab, 0)
        self._tabs.addButton(self.stopwatch_tab, 1)
        nav_layout.addWidget(self.timer_tab, 1)
        nav_layout.addWidget(self.stopwatch_tab, 1)
        layout.addWidget(nav_frame)

        self.stack = QStackedWidget()
        self.countdown = CountdownPane()
        self.stopwatch = StopwatchPane()
        self.stack.addWidget(self.countdown)
        self.stack.addWidget(self.stopwatch)
        layout.addWidget(self.stack, 1)

        self.timer_tab.clicked.connect(lambda: self.stack.setCurrentIndex(0))
        self.stopwatch_tab.clicked.connect(lambda: self.stack.setCurrentIndex(1))

        self.countdown.toggle_requested.connect(self.countdown_toggle_requested.emit)
        self.countdown.reset_requested.connect(self.countdown_reset_requested.emit)
        self.countdown.duration_changed.connect(self.countdown_duration_changed.emit)
        self.stopwatch.toggle_requested.connect(self.stopwatch_toggle_requested.emit)
        self.stopwatch.lap_requested.connect(self.stopwatch_lap_requested.emit)
        self.stopwatch.reset_requested.connect(self.stopwatch_reset_requested.emit)


class SettingsPage(QWidget):
    character_selected = pyqtSignal(str)
    default_action_requested = pyqtSignal(str)
    avatar_action_requested = pyqtSignal(str)
    avatar_custom_requested = pyqtSignal()
    setting_changed = pyqtSignal(str, object)
    refresh_characters_requested = pyqtSignal()
    reset_stats_requested = pyqtSignal()
    open_folder_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        scroll.setWidget(content)
        outer.addWidget(scroll)

        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 5, 2)
        layout.setSpacing(11)

        character_card = card("card")
        character_layout = QVBoxLayout(character_card)
        character_layout.setContentsMargins(15, 13, 15, 14)
        character_layout.setSpacing(8)
        character_layout.addWidget(label("角色", "sectionTitle"))
        character_layout.addWidget(
            label(
                "把角色文件夹放进 characters/，里面至少放一张 PNG 图片即可；"
                "新增或修改后点「刷新角色」。右键桌宠可以切换角色、默认动作以及喂食。",
                "tiny",
                wrap=True,
            )
        )
        self.character_container = QWidget()
        self.character_grid = QGridLayout(self.character_container)
        self.character_grid.setContentsMargins(0, 0, 0, 0)
        self.character_grid.setHorizontalSpacing(7)
        self.character_grid.setVerticalSpacing(7)
        character_layout.addWidget(self.character_container)

        default_row = QHBoxLayout()
        default_row.setSpacing(8)
        default_row.addWidget(label("默认动作", "settingTitle"))
        default_row.addStretch(1)
        self.default_action_button = button("", "secondary")
        self.default_action_button.setMinimumWidth(108)
        self.default_action_button.setToolTip("选择互动时立即显示的动作")
        self.default_action_button.clicked.connect(self._open_default_action_menu)
        default_row.addWidget(self.default_action_button)
        character_layout.addLayout(default_row)

        avatar_row = QHBoxLayout()
        avatar_row.setSpacing(10)
        self.settings_avatar = AvatarWidget(42)
        self.settings_avatar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        avatar_row.addWidget(self.settings_avatar)
        avatar_text = QVBoxLayout()
        avatar_text.setSpacing(1)
        avatar_text.addWidget(label("面板头像", "settingTitle"))
        self.avatar_source_label = label("跟随默认动作", "tiny", wrap=True)
        avatar_text.addWidget(self.avatar_source_label)
        avatar_row.addLayout(avatar_text, 1)
        self.avatar_button = button("更换头像", "secondary")
        self.avatar_button.setToolTip("选择动作图片或自定义图片作为头像")
        self.avatar_button.clicked.connect(self._open_avatar_menu)
        avatar_row.addWidget(self.avatar_button, 0, Qt.AlignmentFlag.AlignVCenter)
        character_layout.addLayout(avatar_row)

        layout.addWidget(character_card)
        self._character_group: QButtonGroup | None = None
        self._character_buttons: dict[str, QPushButton] = {}
        self._current_character: Character | None = None
        self._avatar_mode = "action"
        self._avatar_action: str | None = None

        pet_card = card("card")
        pet_layout = QVBoxLayout(pet_card)
        pet_layout.setContentsMargins(15, 13, 15, 14)
        pet_layout.setSpacing(10)
        pet_layout.addWidget(label("桌宠", "sectionTitle"))

        self.scale_row = SliderRow(
            "桌宠大小",
            60,
            160,
            100,
            lambda value: f"{value}%",
        )
        self.scale_row.value_changed.connect(
            lambda value: self.setting_changed.emit("scale", value / 100.0)
        )
        pet_layout.addWidget(self.scale_row)

        self.duration_row = SliderRow(
            "动作停留时长",
            MIN_ACTION_INTERVAL_SECONDS,
            MAX_ACTION_INTERVAL_SECONDS,
            DEFAULT_ACTION_INTERVAL_SECONDS,
            lambda value: f"{value} 秒",
            logarithmic=True,
        )
        duration_tip = "闲置时每个动作停留多少秒，之后随机切换到下一个动作（最高 3600 秒）"
        self.duration_row.setToolTip(duration_tip)
        self.duration_row.slider.setToolTip(duration_tip)
        self.duration_row.value_changed.connect(
            lambda value: self.setting_changed.emit("action_interval_seconds", value)
        )
        pet_layout.addWidget(self.duration_row)

        self.on_top_row = ToggleRow(
            "始终置顶",
            "让桌宠一直待在其他窗口上方",
            True,
        )
        self.on_top_row.toggled.connect(
            lambda checked: self.setting_changed.emit("always_on_top", checked)
        )
        pet_layout.addWidget(self.on_top_row)

        self.lock_row = ToggleRow(
            "锁定位置",
            "固定桌宠的位置，单击说话仍然可用",
            False,
        )
        self.lock_row.toggled.connect(
            lambda checked: self.setting_changed.emit("locked", checked)
        )
        pet_layout.addWidget(self.lock_row)

        self.drop_to_bottom_row = ToggleRow(
            "拖拽后落到底部",
            "开启后，松开鼠标会落到当前屏幕底部并弹一下；关闭后，停在松开的位置",
            True,
        )
        self.drop_to_bottom_row.toggled.connect(
            lambda checked: self.setting_changed.emit("drop_to_bottom", checked)
        )
        pet_layout.addWidget(self.drop_to_bottom_row)

        self.drag_inertia_row = ToggleRow(
            "拖拽惯性",
            "开启后，快速松手会沿拖动方向飞出；同时开启「拖拽后落到底部」时会受重力影响，呈抛物线落到底部",
            True,
        )
        self.drag_inertia_row.toggled.connect(
            lambda checked: self.setting_changed.emit("drag_inertia", checked)
        )
        pet_layout.addWidget(self.drag_inertia_row)

        self.inertia_loss_row = SliderRow(
            "速度损失",
            MIN_INERTIA_LOSS,
            MAX_INERTIA_LOSS,
            DEFAULT_INERTIA_LOSS,
            lambda value: f"{value}% / 秒",
        )
        inertia_tip = "每秒损失的速度比例；数值越大，惯性减速越快"
        self.inertia_loss_row.setToolTip(inertia_tip)
        self.inertia_loss_row.slider.setToolTip(inertia_tip)
        self.inertia_loss_row.value_changed.connect(
            lambda value: self.setting_changed.emit("inertia_loss", value)
        )
        pet_layout.addWidget(self.inertia_loss_row)
        layout.addWidget(pet_card)

        maintenance_card = card("card")
        maintenance_layout = QVBoxLayout(maintenance_card)
        maintenance_layout.setContentsMargins(15, 13, 15, 14)
        maintenance_layout.setSpacing(9)
        maintenance_layout.addWidget(label("维护", "sectionTitle"))
        buttons_row = QHBoxLayout()
        buttons_row.setSpacing(7)
        refresh_button = button("刷新角色", "secondary")
        refresh_button.clicked.connect(self.refresh_characters_requested.emit)
        open_folder_button = button("角色总目录", "secondary")
        open_folder_button.clicked.connect(self.open_folder_requested.emit)
        reset_button = button("清空统计", "danger")
        reset_button.clicked.connect(self.reset_stats_requested.emit)
        buttons_row.addWidget(refresh_button, 1)
        buttons_row.addWidget(open_folder_button, 1)
        buttons_row.addWidget(reset_button, 1)
        maintenance_layout.addLayout(buttons_row)
        layout.addWidget(maintenance_card)

        footer = label(
            "Desktop Pet 1.0 · 角色文件夹放在 characters/ 下，每张动作图片就是一个动作。",
            "tiny",
            wrap=True,
        )
        footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(footer)
        layout.addStretch(1)

    def set_characters(self, characters: list[Character], current_id: str) -> None:
        while self.character_grid.count():
            item = self.character_grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._character_buttons = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        self._character_group = group

        for index, character in enumerate(characters):
            choice = button(character.name, "chip", checkable=True)
            choice.setToolTip(character.title or character.name)
            choice.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            choice.clicked.connect(
                lambda checked=False, character_id=character.id: self.character_selected.emit(character_id)
            )
            group.addButton(choice)
            self.character_grid.addWidget(choice, index // 2, index % 2)
            self._character_buttons[character.id] = choice
            if character.id == current_id:
                choice.setChecked(True)

    def set_current_character(self, character: Character) -> None:
        self._current_character = character
        for key, choice in self._character_buttons.items():
            choice.setChecked(key == character.id)
        action = character.actions.get(character.default_action)
        label_text = action.label if action is not None else character.default_action
        self.default_action_button.setText(f"{label_text} ▾")

    def set_avatar(
        self,
        pixmap: QPixmap,
        description: str,
        mode: str,
        action: str | None,
    ) -> None:
        self._avatar_mode = mode
        self._avatar_action = action
        self.avatar_source_label.setText(description)
        if self._current_character is not None:
            self.settings_avatar.set_avatar(pixmap, self._current_character.accent)

    def _open_default_action_menu(self) -> None:
        character = self._current_character
        if character is None:
            return
        menu = QMenu(self)
        group = QActionGroup(menu)
        group.setExclusive(True)
        for name, pet_action in character.actions.items():
            entry = QAction(QIcon(pet_action.image), pet_action.label, menu)
            entry.setCheckable(True)
            entry.setChecked(name == character.default_action)
            entry.triggered.connect(
                lambda checked=False, action_name=name: self.default_action_requested.emit(action_name)
            )
            group.addAction(entry)
            menu.addAction(entry)
        menu.exec(
            self.default_action_button.mapToGlobal(
                self.default_action_button.rect().bottomLeft()
            )
        )

    def _open_avatar_menu(self) -> None:
        character = self._current_character
        if character is None:
            return
        menu = QMenu(self)
        group = QActionGroup(menu)
        group.setExclusive(True)

        follow = QAction("跟随默认动作", menu)
        follow.setCheckable(True)
        follow.setChecked(self._avatar_mode == "action" and self._avatar_action is None)
        follow.triggered.connect(lambda checked=False: self.avatar_action_requested.emit(""))
        group.addAction(follow)
        menu.addAction(follow)
        menu.addSeparator()

        for name, pet_action in character.actions.items():
            entry = QAction(QIcon(pet_action.image), pet_action.label, menu)
            entry.setCheckable(True)
            entry.setChecked(self._avatar_mode == "action" and self._avatar_action == name)
            entry.triggered.connect(
                lambda checked=False, action_name=name: self.avatar_action_requested.emit(action_name)
            )
            group.addAction(entry)
            menu.addAction(entry)

        menu.addSeparator()
        custom = QAction("选择自定义图片…", menu)
        custom.triggered.connect(lambda checked=False: self.avatar_custom_requested.emit())
        menu.addAction(custom)

        menu.exec(self.avatar_button.mapToGlobal(self.avatar_button.rect().bottomLeft()))

    def set_settings(self, settings: dict[str, object]) -> None:
        scale = float(settings.get("scale", 1.0))
        action_interval = int(
            settings.get("action_interval_seconds", DEFAULT_ACTION_INTERVAL_SECONDS)
        )
        self.scale_row.set_value(round(scale * 100))
        self.duration_row.set_value(action_interval)
        self.on_top_row.set_checked(bool(settings.get("always_on_top", True)))
        self.lock_row.set_checked(bool(settings.get("locked", False)))
        self.drop_to_bottom_row.set_checked(bool(settings.get("drop_to_bottom", True)))
        self.drag_inertia_row.set_checked(bool(settings.get("drag_inertia", True)))
        self.inertia_loss_row.set_value(
            int(settings.get("inertia_loss", DEFAULT_INERTIA_LOSS))
        )
        self.inertia_loss_row.setEnabled(bool(settings.get("drag_inertia", True)))
