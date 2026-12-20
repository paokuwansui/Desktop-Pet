"""Frameless companion dashboard window."""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .assets import Character
from .pages import (
    FocusPage,
    HydratePage,
    SettingsPage,
    TodayPage,
    ToolsPage,
    button,
    label,
)
from .theme import daylight_factor
from .widgets import AmbientPanel, AvatarWidget

PAGE_TITLES = {
    "today": "今日",
    "focus": "专注",
    "hydrate": "喝水",
    "tools": "工具",
    "settings": "设置",
}


class HeaderBar(QWidget):
    close_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(54)
        self._drag_offset: QPoint | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(11)

        self.avatar = AvatarWidget(52)
        self.avatar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.avatar)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)
        self.name_label = label("", "panelTitle")
        self.title_label = label("", "panelSubtitle")
        self.name_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        text_layout.addStretch(1)
        text_layout.addWidget(self.name_label)
        text_layout.addWidget(self.title_label)
        text_layout.addStretch(1)
        layout.addLayout(text_layout, 1)

        self.close_button = button("×", "icon")
        self.close_button.setFixedSize(33, 33)
        self.close_button.setToolTip("收起陪伴面板")
        self.close_button.clicked.connect(self.close_requested.emit)
        layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_character(self, character: Character, avatar) -> None:
        self.avatar.set_avatar(avatar, character.accent)
        self.name_label.setText(character.name)
        self.title_label.setText(character.title or "桌面陪伴中")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.window().frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.window().move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)


class CompanionPanel(QWidget):
    speak_requested = pyqtSignal()
    feed_requested = pyqtSignal()
    quick_focus_requested = pyqtSignal()
    quick_drink_requested = pyqtSignal()
    focus_toggle_requested = pyqtSignal()
    focus_reset_requested = pyqtSignal()
    focus_skip_requested = pyqtSignal()
    focus_config_changed = pyqtSignal(int, int, bool)
    hydration_drink_requested = pyqtSignal()
    hydration_snooze_requested = pyqtSignal()
    hydration_clear_requested = pyqtSignal()
    hydration_config_changed = pyqtSignal(int, int)
    countdown_toggle_requested = pyqtSignal()
    countdown_reset_requested = pyqtSignal()
    countdown_duration_changed = pyqtSignal(int)
    stopwatch_toggle_requested = pyqtSignal()
    stopwatch_lap_requested = pyqtSignal()
    stopwatch_reset_requested = pyqtSignal()
    character_selected = pyqtSignal(str)
    default_action_requested = pyqtSignal(str)
    avatar_action_requested = pyqtSignal(str)
    avatar_custom_requested = pyqtSignal()
    setting_changed = pyqtSignal(str, object)
    refresh_characters_requested = pyqtSignal()
    reset_stats_requested = pyqtSignal()
    open_folder_requested = pyqtSignal()
    close_requested = pyqtSignal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowTitle("Desktop Pet · Companion")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        self.setFixedSize(452, 660)
        self._allow_close = False
        self._character: Character | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(0)

        self.frame = AmbientPanel()
        self.frame.setObjectName("PanelFrame")
        shadow = QGraphicsDropShadowEffect(self.frame)
        shadow.setBlurRadius(48)
        shadow.setOffset(0, 14)
        shadow.setColor(QColor(0, 0, 0, 165))
        self.frame.setGraphicsEffect(shadow)
        outer.addWidget(self.frame)

        layout = QVBoxLayout(self.frame)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(11)

        self.header = HeaderBar()
        layout.addWidget(self.header)

        nav_frame = QFrame()
        nav_frame.setProperty("variant", "navBar")
        nav_layout = QHBoxLayout(nav_frame)
        nav_layout.setContentsMargins(4, 4, 4, 4)
        nav_layout.setSpacing(4)
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[str, QPushButton] = {}
        for index, (name, title) in enumerate(PAGE_TITLES.items()):
            nav_button = button(title, "nav", checkable=True)
            self._nav_buttons[name] = nav_button
            self._nav_group.addButton(nav_button, index)
            nav_layout.addWidget(nav_button, 1)
            nav_button.clicked.connect(
                lambda checked=False, page_name=name: self.show_page(page_name)
            )
        layout.addWidget(nav_frame)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        self.today_page = TodayPage()
        self.focus_page = FocusPage()
        self.hydrate_page = HydratePage()
        self.tools_page = ToolsPage()
        self.settings_page = SettingsPage()
        self._pages: dict[str, QWidget] = {
            "today": self.today_page,
            "focus": self.focus_page,
            "hydrate": self.hydrate_page,
            "tools": self.tools_page,
            "settings": self.settings_page,
        }
        for page in self._pages.values():
            self.stack.addWidget(page)

        self.header.close_requested.connect(self.close_requested.emit)
        self._connect_pages()
        self.show_page("today")

    def _connect_pages(self) -> None:
        self.today_page.speak_requested.connect(self.speak_requested.emit)
        self.today_page.feed_requested.connect(self.feed_requested.emit)
        self.today_page.quick_focus_requested.connect(self.quick_focus_requested.emit)
        self.today_page.quick_drink_requested.connect(self.quick_drink_requested.emit)

        self.focus_page.toggle_requested.connect(self.focus_toggle_requested.emit)
        self.focus_page.reset_requested.connect(self.focus_reset_requested.emit)
        self.focus_page.skip_requested.connect(self.focus_skip_requested.emit)
        self.focus_page.config_changed.connect(self.focus_config_changed.emit)

        self.hydrate_page.drink_requested.connect(self.hydration_drink_requested.emit)
        self.hydrate_page.snooze_requested.connect(self.hydration_snooze_requested.emit)
        self.hydrate_page.clear_requested.connect(self.hydration_clear_requested.emit)
        self.hydrate_page.config_changed.connect(self.hydration_config_changed.emit)

        self.tools_page.countdown_toggle_requested.connect(self.countdown_toggle_requested.emit)
        self.tools_page.countdown_reset_requested.connect(self.countdown_reset_requested.emit)
        self.tools_page.countdown_duration_changed.connect(self.countdown_duration_changed.emit)
        self.tools_page.stopwatch_toggle_requested.connect(self.stopwatch_toggle_requested.emit)
        self.tools_page.stopwatch_lap_requested.connect(self.stopwatch_lap_requested.emit)
        self.tools_page.stopwatch_reset_requested.connect(self.stopwatch_reset_requested.emit)

        self.settings_page.character_selected.connect(self.character_selected.emit)
        self.settings_page.default_action_requested.connect(self.default_action_requested.emit)
        self.settings_page.avatar_action_requested.connect(self.avatar_action_requested.emit)
        self.settings_page.avatar_custom_requested.connect(self.avatar_custom_requested.emit)
        self.settings_page.setting_changed.connect(self.setting_changed.emit)
        self.settings_page.refresh_characters_requested.connect(self.refresh_characters_requested.emit)
        self.settings_page.reset_stats_requested.connect(self.reset_stats_requested.emit)
        self.settings_page.open_folder_requested.connect(self.open_folder_requested.emit)

    def show_page(self, name: str) -> None:
        page = self._pages.get(name)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        nav_button = self._nav_buttons.get(name)
        if nav_button is not None and not nav_button.isChecked():
            nav_button.setChecked(True)

    def current_page_name(self) -> str:
        current = self.stack.currentWidget()
        for name, page in self._pages.items():
            if page is current:
                return name
        return "today"

    def set_characters(self, characters: list[Character], current_id: str) -> None:
        self.settings_page.set_characters(characters, current_id)

    def set_character(self, character: Character, avatar) -> None:
        self._character = character
        self.header.set_character(character, avatar)
        self.today_page.set_character(character, avatar)
        self.settings_page.set_current_character(character)

    def set_avatar(self, pixmap, description: str, mode: str, action: str | None) -> None:
        if self._character is not None:
            self.header.avatar.set_avatar(pixmap, self._character.accent)
            self.today_page.avatar.set_avatar(pixmap, self._character.accent)
        self.settings_page.set_avatar(pixmap, description, mode, action)

    def set_avatar_state(self, pixmap, description: str, mode: str, action: str | None) -> None:
        self.settings_page.set_avatar(pixmap, description, mode, action)

    def update_clock(self, now: datetime) -> None:
        self.today_page.update_clock(now)
        self.frame.set_daylight(daylight_factor(now))

    def set_stats(
        self,
        focus_minutes: int,
        water_cups: int,
        water_goal: int,
        interactions: int,
    ) -> None:
        self.today_page.set_stats(focus_minutes, water_cups, water_goal, interactions)

    def set_preview_phrase(self, text: str) -> None:
        self.today_page.set_preview_phrase(text)

    def set_vitals(self, mood: float, fullness: float) -> None:
        self.today_page.set_vitals(mood, fullness)

    def set_pet_settings(self, settings: dict[str, object]) -> None:
        self.settings_page.set_settings(settings)

    def update_focus_state(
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
        self.focus_page.update_state(
            phase,
            remaining,
            duration,
            running,
            sessions_in_set,
            cycles,
            today_minutes,
            today_sessions,
        )

    def set_focus_config(
        self,
        focus_minutes: int,
        break_minutes: int,
        auto_start: bool,
        editable: bool,
    ) -> None:
        self.focus_page.set_config(focus_minutes, break_minutes, auto_start, editable)

    def update_hydration_state(
        self,
        cups: int,
        goal: int,
        remaining: float,
        goal_reached: bool,
    ) -> None:
        self.hydrate_page.update_state(cups, goal, remaining, goal_reached)

    def set_hydration_config(self, interval_minutes: int, goal_cups: int) -> None:
        self.hydrate_page.set_config(interval_minutes, goal_cups)

    def update_countdown_state(self, remaining: float, duration: float, running: bool) -> None:
        self.tools_page.countdown.update_state(remaining, duration, running)

    def set_countdown_duration(self, seconds: int) -> None:
        self.tools_page.countdown.set_duration(seconds)

    def update_stopwatch_state(self, elapsed: float, running: bool, laps: list[float]) -> None:
        self.tools_page.stopwatch.update_state(elapsed, running, laps)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_requested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:
        if self._allow_close:
            event.accept()
            return
        event.ignore()
        self.close_requested.emit()

    def prepare_for_quit(self) -> None:
        self._allow_close = True
