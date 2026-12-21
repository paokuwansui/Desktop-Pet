"""Application controller: character state, timers, tray and persistence."""

from __future__ import annotations

import base64
import json
import math
import random
import sys
import time
from datetime import date, datetime
from pathlib import Path

from PyQt6.QtCore import (
    QBuffer,
    QByteArray,
    QEasingCurve,
    QIODevice,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSequentialAnimationGroup,
    QSettings,
    Qt,
    QTimer,
    QUrl,
)
from PyQt6.QtGui import (
    QAction,
    QActionGroup,
    QDesktopServices,
    QGuiApplication,
    QIcon,
    QPixmap,
)
from PyQt6.QtWidgets import QApplication, QFileDialog, QMenu, QSystemTrayIcon

from .assets import (
    DEFAULT_ACTION_INTERVAL_SECONDS,
    DEFAULT_INERTIA_LOSS,
    MAX_ACTION_INTERVAL_SECONDS,
    MAX_INERTIA_LOSS,
    MIN_ACTION_INTERVAL_SECONDS,
    MIN_INERTIA_LOSS,
    Character,
    characters_directory,
    load_characters,
)
from .panel import CompanionPanel
from .services import (
    CountdownTimer,
    HydrationTracker,
    PetVitals,
    PomodoroTimer,
    Stopwatch,
)
from .widgets import PetWindow, SpeechBubble, alert, confirm, square_avatar_pixmap

APP_DIR = Path(__file__).resolve().parent.parent
PAUSE_DRAG_DISTANCE = 6
ACTION_INTERVAL_SETTINGS_VERSION = 2
LEGACY_DEFAULT_ACTION_INTERVAL_SECONDS = 10
INERTIA_TICK_MS = 16
INERTIA_MIN_START_SPEED = 160.0
INERTIA_MAX_SPEED = 2400.0
INERTIA_STOP_SPEED = 80.0
INERTIA_BOUNCE = 0.86
INERTIA_GRAVITY = 1600.0
INERTIA_FLOOR_BOUNCE = 0.55
INERTIA_FLOOR_SETTLE_SPEED = 85.0


class PetController(QObject):
    """Owns the pet window, dashboard, timers and persistent preferences."""

    def __init__(
        self,
        app: QApplication,
        settings: QSettings | None = None,
        project_root: Path | None = None,
    ) -> None:
        super().__init__(app)
        self.app = app
        self.settings = settings if settings is not None else QSettings()
        self.project_root = project_root or APP_DIR
        self.characters_root = characters_directory(self.project_root)
        self._rng = random.Random()

        self.characters, self._asset_warnings = load_characters(self.project_root)
        if not self.characters:
            raise RuntimeError(
                "没有找到可用的角色文件夹。\n"
                f"请在 {self.characters_root} 下创建角色文件夹，"
                "每个文件夹里至少放一张 PNG 动作图片；config.json 可选。"
            )
        self._character_map = {character.id: character for character in self.characters}
        self._print_asset_warnings(self._asset_warnings)
        self._load_default_action_overrides()

        self.current_action_name: str | None = None
        self._dragging = False
        self._drop_animation: QSequentialAnimationGroup | None = None
        self._drop_target: QPoint | None = None
        self._inertia_timer: QTimer | None = None
        self._inertia_active = False
        self._inertia_vx = 0.0
        self._inertia_vy = 0.0
        self._inertia_last_tick = 0.0
        self._inertia_screen = QRect()
        self._inertia_resting = False
        self._focus_config_editable: bool | None = None
        self._first_run = not self.settings.contains("has_launched")
        self._quitting = False
        self._tray: QSystemTrayIcon | None = None
        self._tray_menu: QMenu | None = None

        self._load_preferences()
        self._load_vitals()
        self._init_services()
        self._init_windows()
        self._init_timers()
        self._init_panel()
        self._connect_signals()
        self._setup_tray()
        self._update_icons()

        self.app.aboutToQuit.connect(self._on_about_to_quit)

    # ------------------------------------------------------------------
    # Preferences and services
    # ------------------------------------------------------------------
    def _setting_int(self, key: str, default: int) -> int:
        try:
            return int(self.settings.value(key, default))
        except (TypeError, ValueError):
            return default

    def _setting_float(self, key: str, default: float) -> float:
        try:
            return float(self.settings.value(key, default))
        except (TypeError, ValueError):
            return default

    def _setting_bool(self, key: str, default: bool) -> bool:
        value = self.settings.value(key, default)
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "on"}

    @staticmethod
    def _clamp(value: float, low: float, high: float) -> float:
        return max(low, min(high, value))

    def _load_default_action_overrides(self) -> None:
        for character in self.characters:
            stored = self.settings.value(f"default_action_{character.id}", "")
            if isinstance(stored, str) and stored in character.actions:
                character.default_action = stored

    def _load_preferences(self) -> None:
        selected_id = str(self.settings.value("selected_character", "") or "")
        self.character: Character = self._character_map.get(selected_id) or self.characters[0]

        self._scale = self._clamp(self._setting_float("scale", 1.0), 0.6, 1.6)
        self._action_interval_seconds = self._load_action_interval_seconds()
        self._always_on_top = self._setting_bool("always_on_top", True)
        self._locked = self._setting_bool("locked", False)
        self._drop_to_bottom = self._setting_bool("drop_to_bottom", True)
        self._drag_inertia = self._setting_bool("drag_inertia", True)
        self._inertia_loss = max(
            MIN_INERTIA_LOSS,
            min(
                MAX_INERTIA_LOSS,
                self._setting_int("inertia_loss", DEFAULT_INERTIA_LOSS),
            ),
        )

        self._focus_minutes = max(1, min(180, self._setting_int("focus_minutes", 25)))
        self._short_break_minutes = max(1, min(60, self._setting_int("short_break_minutes", 5)))
        self._auto_start_focus = self._setting_bool("auto_start_focus", True)

        self._water_interval = max(15, min(120, self._setting_int("water_interval", 45)))
        self._water_goal = max(1, min(16, self._setting_int("water_goal", 8)))
        self._countdown_minutes = max(1, min(180, self._setting_int("countdown_minutes", 10)))

        self._today = date.today().isoformat()
        stored_date = str(self.settings.value("stats_date", self._today))
        if stored_date == self._today:
            self._focus_minutes_today = max(0, self._setting_int("stats_focus_minutes", 0))
            self._focus_sessions_today = max(0, self._setting_int("stats_focus_sessions", 0))
            self._interactions_today = max(0, self._setting_int("stats_interactions", 0))
        else:
            self._focus_minutes_today = 0
            self._focus_sessions_today = 0
            self._interactions_today = 0

        self._saved_position: QPoint | None = None
        if self.settings.contains("position_x") and self.settings.contains("position_y"):
            self._saved_position = QPoint(
                self._setting_int("position_x", 0),
                self._setting_int("position_y", 0),
            )

        self._hydration_cups = 0
        self._hydration_date: str | None = None
        self._hydration_next_due: float | None = None
        raw_state = self.settings.value("hydration_state", "")
        if isinstance(raw_state, str) and raw_state.strip():
            try:
                parsed = json.loads(raw_state)
            except (TypeError, json.JSONDecodeError):
                parsed = None
            if isinstance(parsed, dict):
                try:
                    self._hydration_cups = max(0, int(parsed.get("cups", 0)))
                    date_value = parsed.get("date")
                    self._hydration_date = date_value if isinstance(date_value, str) else None
                    next_due_value = parsed.get("next_due")
                    if isinstance(next_due_value, (int, float)) and not isinstance(next_due_value, bool):
                        self._hydration_next_due = float(next_due_value)
                except (TypeError, ValueError):
                    self._hydration_cups = 0
                    self._hydration_date = None
                    self._hydration_next_due = None

    def _load_action_interval_seconds(self) -> int:
        version = self._setting_int("action_interval_settings_version", 1)
        has_interval = self.settings.contains("action_interval_seconds")
        if has_interval:
            seconds = self._setting_int(
                "action_interval_seconds",
                DEFAULT_ACTION_INTERVAL_SECONDS,
            )
        else:
            # Migrate the older 0.5x-2.0x delay multiplier relative to the
            # current default.
            legacy_scale = self._setting_float("duration_scale", 1.0)
            seconds = round(
                DEFAULT_ACTION_INTERVAL_SECONDS
                * self._clamp(legacy_scale, 0.5, 2.0)
            )
        seconds = max(
            MIN_ACTION_INTERVAL_SECONDS,
            min(MAX_ACTION_INTERVAL_SECONDS, int(seconds)),
        )
        if version < ACTION_INTERVAL_SETTINGS_VERSION:
            if seconds == LEGACY_DEFAULT_ACTION_INTERVAL_SECONDS:
                seconds = DEFAULT_ACTION_INTERVAL_SECONDS
            self.settings.setValue("action_interval_seconds", seconds)
            self.settings.setValue(
                "action_interval_settings_version",
                ACTION_INTERVAL_SETTINGS_VERSION,
            )
        elif not has_interval:
            self.settings.setValue("action_interval_seconds", seconds)
        return seconds

    def _load_vitals(self) -> None:
        now = time.time()
        self._vitals: dict[str, PetVitals] = {}
        for character in self.characters:
            self._ensure_vitals(character, now=now)

    def _init_services(self) -> None:
        now = time.time()
        self.focus = PomodoroTimer(
            self._focus_minutes,
            self._short_break_minutes,
            long_break_minutes=15,
            cycles_before_long=4,
        )
        self.countdown = CountdownTimer(self._countdown_minutes * 60)
        self.stopwatch = Stopwatch()
        self.hydration = HydrationTracker(
            self._water_goal,
            self._water_interval,
            cups=self._hydration_cups,
            state_date=self._hydration_date,
            next_due=self._hydration_next_due,
            now=now,
        )
        self._last_saved_hydration = self._hydration_tuple()

    def _hydration_tuple(self) -> tuple[int, str, float]:
        return (self.hydration.cups, self.hydration.date, round(self.hydration.next_due, 3))

    # ------------------------------------------------------------------
    # Character presentation: avatar and vitals
    # ------------------------------------------------------------------
    def _vitals_for(self, character: Character | None = None) -> PetVitals:
        character = character or self.character
        return self._ensure_vitals(character)

    def _ensure_vitals(self, character: Character, *, now: float | None = None) -> PetVitals:
        state = self._vitals.get(character.id)
        if state is not None:
            return state
        raw = self.settings.value(f"vitals_{character.id}", "")
        parsed = None
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
            except (TypeError, json.JSONDecodeError):
                parsed = None
        state = PetVitals.from_state(parsed, now=now)
        self._vitals[character.id] = state
        return state

    def _refresh_vitals_ui(self) -> None:
        state = self._vitals_for()
        state.tick()
        self.panel.set_vitals(state.mood, state.fullness)

    def _save_vitals(self, character_id: str | None = None) -> None:
        ids = [character_id] if character_id is not None else list(self._vitals)
        for cid in ids:
            state = self._vitals.get(cid)
            if state is not None:
                self.settings.setValue(
                    f"vitals_{cid}",
                    json.dumps(state.as_dict(), ensure_ascii=False),
                )

    def _avatar_visual(
        self,
        character: Character | None = None,
    ) -> tuple[QPixmap, str, str, str | None]:
        character = character or self.character
        mode = str(self.settings.value(f"avatar_mode_{character.id}", "action") or "action")
        action_name = str(self.settings.value(f"avatar_action_{character.id}", "") or "")
        custom_data = str(self.settings.value(f"avatar_data_{character.id}", "") or "")

        if mode == "custom" and custom_data:
            raw = QByteArray.fromBase64(custom_data.encode("ascii", "ignore"))
            custom = QPixmap()
            if not raw.isEmpty() and custom.loadFromData(raw, "PNG") and not custom.isNull():
                return custom, "自定义图片", "custom", None

        if action_name not in character.actions:
            action_name = ""
        if action_name:
            return (
                character.actions[action_name].image,
                f"动作图片：{character.actions[action_name].label}",
                "action",
                action_name,
            )
        fallback = character.actions[character.default_action]
        return fallback.image, "跟随默认动作", "action", None

    def _avatar_pixmap(self, character: Character | None = None) -> QPixmap:
        return self._avatar_visual(character)[0]

    def _sync_avatar_ui(self) -> None:
        pixmap, description, mode, action = self._avatar_visual()
        self.panel.set_avatar(pixmap, description, mode, action)
        self._update_icons()

    def _sync_character_ui(self) -> None:
        self.panel.set_character(self.character, self._avatar_pixmap())
        self._sync_avatar_ui()

    def _set_avatar_action(self, action_name: str) -> None:
        if action_name and action_name not in self.character.actions:
            return
        self.settings.setValue(f"avatar_mode_{self.character.id}", "action")
        self.settings.setValue(f"avatar_action_{self.character.id}", action_name)
        self._sync_avatar_ui()

    def _choose_custom_avatar(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self.panel,
            "选择自定义头像",
            str(self.project_root),
            "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp *.gif)",
        )
        if not path:
            return
        pixmap = QPixmap(path)
        if pixmap.isNull():
            alert(self.panel, "头像读取失败", "这个文件无法作为图片读取，请换一张试试。")
            return
        scaled = pixmap.scaled(
            256,
            256,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        buffer = QBuffer()
        if not buffer.open(QIODevice.OpenModeFlag.WriteOnly) or not scaled.save(buffer, "PNG"):
            alert(self.panel, "头像保存失败", "无法处理这张图片，请换一张试试。")
            return
        encoded = base64.b64encode(bytes(buffer.data())).decode("ascii")
        buffer.close()
        self.settings.setValue(f"avatar_mode_{self.character.id}", "custom")
        self.settings.setValue(f"avatar_data_{self.character.id}", encoded)
        self._sync_avatar_ui()

    def _set_default_action(self, action_name: str) -> None:
        if action_name not in self.character.actions:
            return
        if self.character.default_action == action_name:
            self._show_default_action()
            return
        self.character.default_action = action_name
        self.settings.setValue(f"default_action_{self.character.id}", action_name)
        self._sync_character_ui()
        self._show_default_action()

    # ------------------------------------------------------------------
    # Window construction
    # ------------------------------------------------------------------
    def _init_windows(self) -> None:
        self.pet = PetWindow()
        self.pet.set_accent(self.character.accent)
        self.pet.set_scale(self._scale)
        self.pet.set_locked(self._locked)
        if not self._always_on_top:
            self.pet.set_always_on_top(False)
        self.bubble = SpeechBubble()
        self.panel = CompanionPanel()

    def _init_panel(self) -> None:
        self.panel.set_characters(self.characters, self.character.id)
        self._sync_character_ui()
        self.panel.set_pet_settings(self._settings_snapshot())
        self.panel.set_hydration_config(self._water_interval, self._water_goal)
        self.panel.set_countdown_duration(round(self.countdown.duration))
        self._refresh_all_panel(force_focus_config=True)

    def _init_timers(self) -> None:
        self._action_timer = QTimer(self)
        self._action_timer.setSingleShot(True)
        self._action_timer.timeout.connect(self._choose_random_action)

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(200)
        self._tick_timer.timeout.connect(self._on_tick)

        self._stopwatch_timer = QTimer(self)
        self._stopwatch_timer.setInterval(30)
        self._stopwatch_timer.timeout.connect(self._on_stopwatch_tick)

        self._inertia_timer = QTimer(self)
        self._inertia_timer.setInterval(INERTIA_TICK_MS)
        self._inertia_timer.timeout.connect(self._advance_inertia)

        self._startup_greeting_timer = QTimer(self)
        self._startup_greeting_timer.setSingleShot(True)
        self._startup_greeting_timer.timeout.connect(self._startup_greeting)

        self._first_run_panel_timer = QTimer(self)
        self._first_run_panel_timer.setSingleShot(True)
        self._first_run_panel_timer.timeout.connect(self.show_panel)

    def _connect_signals(self) -> None:
        self.pet.clicked.connect(self._on_pet_clicked)
        self.pet.drag_started.connect(self._on_drag_started)
        self.pet.drag_finished.connect(self._on_drag_finished)
        self.pet.moved.connect(self._on_pet_moved)
        self.pet.menu_requested.connect(self._show_context_menu)
        self.pet.zoom_requested.connect(self._on_zoom_requested)
        self.pet.close_requested.connect(self._on_pet_close_requested)

        self.panel.close_requested.connect(self.hide_panel)
        self.panel.speak_requested.connect(self._on_panel_speak)
        self.panel.feed_requested.connect(self._feed_pet)
        self.panel.quick_focus_requested.connect(self._on_quick_focus)
        self.panel.quick_drink_requested.connect(self._on_drink_water)

        self.panel.focus_toggle_requested.connect(self._toggle_focus)
        self.panel.focus_reset_requested.connect(self._reset_focus)
        self.panel.focus_skip_requested.connect(self._skip_focus)
        self.panel.focus_config_changed.connect(self._on_focus_config_changed)

        self.panel.hydration_drink_requested.connect(self._on_drink_water)
        self.panel.hydration_snooze_requested.connect(self._on_snooze_water)
        self.panel.hydration_clear_requested.connect(self._confirm_clear_hydration)
        self.panel.hydration_config_changed.connect(self._on_water_config_changed)

        self.panel.countdown_toggle_requested.connect(self._toggle_countdown)
        self.panel.countdown_reset_requested.connect(self._reset_countdown)
        self.panel.countdown_duration_changed.connect(self._set_countdown_duration)

        self.panel.stopwatch_toggle_requested.connect(self._toggle_stopwatch)
        self.panel.stopwatch_lap_requested.connect(self._lap_stopwatch)
        self.panel.stopwatch_reset_requested.connect(self._reset_stopwatch)

        self.panel.character_selected.connect(self.switch_character)
        self.panel.default_action_requested.connect(self._set_default_action)
        self.panel.avatar_action_requested.connect(self._set_avatar_action)
        self.panel.avatar_custom_requested.connect(self._choose_custom_avatar)
        self.panel.setting_changed.connect(self._on_setting_changed)
        self.panel.refresh_characters_requested.connect(self._refresh_characters)
        self.panel.reset_stats_requested.connect(self._confirm_reset_stats)
        self.panel.open_folder_requested.connect(self._open_characters_folder)

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self)
        menu = QMenu()
        menu.aboutToShow.connect(self._rebuild_tray_menu)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.setIcon(self._window_icon())
        tray.setToolTip(f"{self.character.name} · Desktop Pet")
        tray.show()
        self._tray = tray
        self._tray_menu = menu

    def _window_icon(self) -> QIcon:
        return QIcon(square_avatar_pixmap(self._avatar_pixmap(), 64))

    def _update_icons(self) -> None:
        icon = self._window_icon()
        self.app.setWindowIcon(icon)
        self.pet.setWindowTitle(f"{self.character.name} · Desktop Pet")
        self.pet.setWindowIcon(icon)
        self.panel.setWindowTitle(f"{self.character.name} · Companion")
        self.panel.setWindowIcon(icon)
        if self._tray is not None:
            self._tray.setIcon(icon)
            self._tray.setToolTip(f"{self.character.name} · Desktop Pet")

    # ------------------------------------------------------------------
    # Start, geometry and panel visibility
    # ------------------------------------------------------------------
    def start(self) -> None:
        self._restore_position()
        self._apply_character(self.character, announce=False)
        self.pet.show()
        self.pet.raise_()
        self._tick_timer.start()
        self._refresh_all_panel(force_focus_config=True)
        if self._first_run:
            self.settings.setValue("has_launched", True)
        self._startup_greeting_timer.start(650)
        if self._first_run:
            self._first_run_panel_timer.start(1250)

    def _startup_greeting(self) -> None:
        self._say(event="hello")

    def _available_screen_for_pet(self):
        center = self.pet.frameGeometry().center()
        return QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()

    def _screen_for_point(self, point: QPoint):
        return QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()

    def _position_is_reachable(self, position: QPoint) -> bool:
        target = QRect(position, self.pet.size())
        for screen in QGuiApplication.screens():
            overlap = screen.availableGeometry().intersected(target)
            if overlap.width() >= 80 and overlap.height() >= 80:
                return True
        return False

    def _default_pet_position(self) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return QPoint(80, 80)
        available = screen.availableGeometry()
        return QPoint(
            available.right() - self.pet.width() - 34,
            available.bottom() - self.pet.height() - 44,
        )

    def _clamp_pet_position(self) -> None:
        screen = self._available_screen_for_pet()
        if screen is None:
            return
        available = screen.availableGeometry()
        rect = self.pet.frameGeometry()
        max_x = max(available.left(), available.right() - rect.width() + 1)
        max_y = max(available.top(), available.bottom() - rect.height() + 1)
        x = min(max(rect.x(), available.left()), max_x)
        y = min(max(rect.y(), available.top()), max_y)
        if x != rect.x() or y != rect.y():
            self.pet.move(x, y)

    def _restore_position(self) -> None:
        if self._saved_position is not None and self._position_is_reachable(self._saved_position):
            self.pet.move(self._saved_position)
        else:
            self.pet.move(self._default_pet_position())
        self._clamp_pet_position()

    def _save_position(self) -> None:
        self.settings.setValue("position_x", self.pet.x())
        self.settings.setValue("position_y", self.pet.y())

    def _position_panel(self) -> None:
        pet_rect = self.pet.frameGeometry()
        screen = self._screen_for_point(pet_rect.center())
        if screen is None:
            return
        available = screen.availableGeometry()
        panel_width = self.panel.width()
        panel_height = self.panel.height()

        x = pet_rect.left() - panel_width - 16
        if x < available.left() + 8:
            x = pet_rect.right() + 16
        x = max(available.left() + 8, min(x, available.right() - panel_width - 8))

        y = pet_rect.bottom() - panel_height
        y = max(available.top() + 8, min(y, available.bottom() - panel_height - 8))
        self.panel.move(int(x), int(y))

    def show_panel(self, page: str | None = None) -> None:
        was_visible = self.panel.isVisible()
        if not was_visible:
            self._position_panel()
            self._refresh_all_panel()
            self.panel.show()
        if page:
            self.panel.show_page(page)
        self.panel.raise_()
        self.panel.activateWindow()
        self._update_stopwatch_timer()

    def hide_panel(self) -> None:
        self.panel.hide()
        self._update_stopwatch_timer()

    # ------------------------------------------------------------------
    # Character and action lifecycle
    # ------------------------------------------------------------------
    def switch_character(self, character_id: str) -> None:
        new_character = self._character_map.get(character_id)
        if new_character is None or new_character.id == self.character.id:
            return
        self._apply_character(new_character, announce=True)

    def _apply_character(self, character: Character, *, announce: bool) -> None:
        self._action_timer.stop()
        self._save_vitals()
        self.character = character
        self.pet.set_accent(character.accent)
        self._sync_character_ui()
        self.settings.setValue("selected_character", character.id)
        self.current_action_name = None

        if announce:
            self.pet.celebrate("sparkles")
            self._say(event="switch")
        self._show_default_action()

    def _apply_action(self, action_name: str, *, schedule: bool = True) -> None:
        action = self.character.actions.get(action_name)
        if action is None:
            action_name = self.character.default_action
            action = self.character.actions[action_name]

        self._action_timer.stop()
        self.pet.set_action(action.image)
        self.current_action_name = action_name
        if schedule:
            self._schedule_action_timer()

    def _schedule_action_timer(self) -> None:
        self._action_timer.stop()
        if not self.character.has_other_actions():
            return
        self._action_timer.start(self._action_interval_seconds * 1000)

    def _show_default_action(self, *, schedule: bool = True) -> None:
        self._apply_action(self.character.default_action, schedule=schedule)

    def _choose_random_action(self) -> None:
        if not self.character.actions or not self.character.has_other_actions():
            return
        name = self.character.choose_action(
            avoid=self.current_action_name,
            exclude_default=True,
            rng=self._rng,
        )
        self._apply_action(name)

    # ------------------------------------------------------------------
    # Pet interaction
    # ------------------------------------------------------------------
    def _record_interaction(self) -> None:
        self._interactions_today += 1
        self._save_stats()
        self._refresh_stats_ui()

    def _on_pet_clicked(self) -> None:
        self._pet_click_interaction()

    def _bump_mood(self) -> None:
        state = self._vitals_for()
        state.pet()
        self._save_vitals()
        self._refresh_vitals_ui()

    def _pet_click_interaction(self) -> None:
        self._record_interaction()
        self._bump_mood()
        self.pet.celebrate("hearts")
        self._say(event="click")
        self._show_default_action()
        self.pet.swing()
        self.pet.bounce()

    def _feed_pet(self) -> None:
        state = self._vitals_for()
        gained = state.feed()
        self._record_interaction()
        self._save_vitals()
        self._refresh_vitals_ui()
        self._show_default_action()
        if gained > 0:
            self.pet.celebrate("hearts", 5)
            self._say(event="feed")
        else:
            self._say(event="full")

    def _on_panel_speak(self) -> None:
        if not self.pet.isVisible():
            self._show_pet()
        self._pet_click_interaction()

    def _on_quick_focus(self) -> None:
        self.show_panel("focus")
        if not self.focus.running and self.focus.phase == PomodoroTimer.PHASE_FOCUS:
            self._toggle_focus()

    def _on_drag_started(self) -> None:
        self._dragging = True
        self._stop_drop_animation()
        self._cancel_inertia()
        self.pet.start_dragging_sway()
        self._show_default_action(schedule=False)
        self._say(event=self._drag_phrase_event("pickup"))

    def _on_drag_finished(self, velocity_x: float = 0.0, velocity_y: float = 0.0) -> None:
        self._dragging = False
        self.pet.stop_dragging_sway()
        if self._drag_inertia and self._start_inertia(velocity_x, velocity_y):
            return
        if self._drop_to_bottom:
            self._start_drop_animation()
            return
        self.pet.set_airborne(False)
        self._clamp_pet_position()
        self._save_position()
        self._show_default_action()
        self.pet.bounce()
        self._say(event=self._drag_phrase_event("drop"))

    def _drag_phrase_event(self, event: str) -> str:
        """Prefer the new pickup/drop events, falling back to legacy drag."""

        if self.character.event_phrases.get(event):
            return event
        if self.character.event_phrases.get("drag"):
            return "drag"
        return event

    def _start_inertia(self, velocity_x: float, velocity_y: float) -> bool:
        speed = math.hypot(velocity_x, velocity_y)
        if speed < INERTIA_MIN_START_SPEED:
            return False
        screen = self._available_screen_for_pet()
        if screen is None:
            return False
        self._cancel_inertia()
        if speed > INERTIA_MAX_SPEED:
            scale = INERTIA_MAX_SPEED / speed
            velocity_x *= scale
            velocity_y *= scale
        self._inertia_vx = float(velocity_x)
        self._inertia_vy = float(velocity_y)
        self._inertia_screen = screen.availableGeometry()
        self._inertia_last_tick = time.monotonic()
        self._inertia_active = True
        self._inertia_resting = False
        self.pet.set_airborne(True)
        self._inertia_timer.start()
        return True

    def _cancel_inertia(self) -> None:
        if self._inertia_timer is not None:
            self._inertia_timer.stop()
        self._inertia_active = False
        self._inertia_vx = 0.0
        self._inertia_vy = 0.0
        self._inertia_resting = False
        self.pet.set_airborne(False)

    def _advance_inertia(self) -> None:
        if not self._inertia_active or self._inertia_timer is None:
            return
        now = time.monotonic()
        elapsed = max(0.001, min(0.05, now - self._inertia_last_tick))
        self._inertia_last_tick = now
        retention = (1.0 - self._inertia_loss / 100.0) ** elapsed
        self._inertia_vx *= retention
        self._inertia_vy *= retention
        gravity_mode = self._drop_to_bottom
        if gravity_mode:
            if not self._inertia_resting:
                self._inertia_vy += INERTIA_GRAVITY * elapsed
        else:
            self._inertia_resting = False

        position = self.pet.pos()
        x = position.x() + self._inertia_vx * elapsed
        y = position.y() + self._inertia_vy * elapsed
        area = self._inertia_screen
        min_x = area.left()
        max_x = max(area.left(), area.right() - self.pet.width() + 1)
        min_y = area.top()
        max_y = max(area.top(), area.bottom() - self.pet.height() + 1)
        if x < min_x:
            x = float(min_x)
            self._inertia_vx = abs(self._inertia_vx) * INERTIA_BOUNCE
        elif x > max_x:
            x = float(max_x)
            self._inertia_vx = -abs(self._inertia_vx) * INERTIA_BOUNCE
        if y < min_y:
            y = float(min_y)
            self._inertia_vy = abs(self._inertia_vy) * INERTIA_BOUNCE
            self._inertia_resting = False
        elif y > max_y:
            y = float(max_y)
            if gravity_mode:
                if abs(self._inertia_vy) * INERTIA_FLOOR_BOUNCE < INERTIA_FLOOR_SETTLE_SPEED:
                    self._inertia_vy = 0.0
                    self._inertia_resting = True
                else:
                    self._inertia_vy = (
                        -abs(self._inertia_vy) * INERTIA_FLOOR_BOUNCE
                    )
                    self._inertia_resting = False
            else:
                self._inertia_vy = -abs(self._inertia_vy) * INERTIA_BOUNCE
        self.pet.move(round(x), round(y))

        if self._inertia_resting:
            if abs(self._inertia_vx) < INERTIA_STOP_SPEED:
                self._finish_inertia()
        elif not gravity_mode and (
            math.hypot(self._inertia_vx, self._inertia_vy) < INERTIA_STOP_SPEED
        ):
            self._finish_inertia()

    def _finish_inertia(self) -> None:
        if not self._inertia_active:
            return
        self._cancel_inertia()
        self._clamp_pet_position()
        self._save_position()
        self._show_default_action()
        self.pet.bounce()
        self._say(event=self._drag_phrase_event("drop"))

    def _stop_drop_animation(self, *, snap: bool = False) -> None:
        group = self._drop_animation
        target = self._drop_target
        self._drop_animation = None
        self._drop_target = None
        if group is not None:
            group.stop()
            group.deleteLater()
        self.pet.set_airborne(False)
        if snap and target is not None:
            self.pet.move(target)
            self._save_position()

    def _start_drop_animation(self) -> None:
        self._stop_drop_animation()
        self.pet.set_airborne(True)
        screen = self._available_screen_for_pet()
        if screen is None:
            self.pet.set_airborne(False)
            self._clamp_pet_position()
            self._save_position()
            self._show_default_action()
            return
        available = screen.availableGeometry()
        start = self.pet.pos()
        max_x = max(available.left(), available.right() - self.pet.width() + 1)
        target = QPoint(
            min(max(start.x(), available.left()), max_x),
            available.bottom() - self.pet.height() + 1,
        )
        distance = abs(target.y() - start.y())

        fall = QPropertyAnimation(self.pet, b"pos", self)
        fall.setDuration(int(max(170, min(1000, 170 + distance * 0.75))))
        fall.setStartValue(start)
        fall.setEndValue(target)
        easing = (
            QEasingCurve.Type.InQuad
            if target.y() >= start.y()
            else QEasingCurve.Type.OutQuad
        )
        fall.setEasingCurve(easing)
        fall.finished.connect(self._on_drop_impact)

        bounce_height = round(max(14.0, min(40.0, distance * 0.07)))
        second_height = round(bounce_height * 0.35)
        bounce_up = QPoint(0, bounce_height)
        second_up = QPoint(0, second_height)

        def position_animation(
            begin: QPoint,
            end: QPoint,
            duration: int,
            curve: QEasingCurve.Type,
        ) -> QPropertyAnimation:
            animation = QPropertyAnimation(self.pet, b"pos", self)
            animation.setDuration(duration)
            animation.setStartValue(begin)
            animation.setEndValue(end)
            animation.setEasingCurve(curve)
            return animation

        group = QSequentialAnimationGroup(self)
        group.addAnimation(fall)
        group.addAnimation(
            position_animation(target, target - bounce_up, 140, QEasingCurve.Type.OutQuad)
        )
        group.addAnimation(
            position_animation(target - bounce_up, target, 180, QEasingCurve.Type.InQuad)
        )
        group.addAnimation(
            position_animation(target, target - second_up, 90, QEasingCurve.Type.OutQuad)
        )
        group.addAnimation(
            position_animation(target - second_up, target, 130, QEasingCurve.Type.InQuad)
        )
        group.finished.connect(self._on_drop_landed)
        self._drop_animation = group
        self._drop_target = target
        group.start()

    def _on_drop_impact(self) -> None:
        if self._drop_animation is None:
            return
        self.pet.bounce()
        self._say(event=self._drag_phrase_event("drop"))

    def _on_drop_landed(self) -> None:
        group = self._drop_animation
        if group is None:
            return
        self.pet.set_airborne(False)
        self._drop_animation = None
        self._drop_target = None
        if group is not None:
            group.deleteLater()
        self._clamp_pet_position()
        self._save_position()
        self._show_default_action()

    def _on_pet_moved(self) -> None:
        self.bubble.follow(self.pet.frameGeometry())

    def _on_pet_close_requested(self) -> None:
        if self._tray is not None:
            self.hide_pet()
        else:
            self.quit()

    def _on_zoom_requested(self, delta: int) -> None:
        step = 0.05 if delta > 0 else -0.05
        self._set_scale(round(self._scale + step, 2))

    def _say(self, event: str | None = None, text: str | None = None) -> str:
        phrase = text if text is not None else self.character.choose_phrase(event, self._rng)
        self.panel.set_preview_phrase(phrase)
        if self.pet.isVisible():
            self.bubble.say(phrase, self.pet.frameGeometry(), self.character.accent)
        return phrase

    def _notify(self, title: str, message: str) -> None:
        if self._tray is not None and self._tray.isVisible():
            self._tray.showMessage(
                title,
                message,
                QSystemTrayIcon.MessageIcon.Information,
                6500,
            )

    # ------------------------------------------------------------------
    # Context menus and tray
    # ------------------------------------------------------------------
    def _add_character_menu(self, menu: QMenu) -> None:
        submenu = menu.addMenu("切换角色")
        group = QActionGroup(submenu)
        group.setExclusive(True)
        for character in self.characters:
            action = QAction(character.name, submenu)
            action.setCheckable(True)
            action.setChecked(character.id == self.character.id)
            action.setToolTip(character.title or character.name)
            action.triggered.connect(
                lambda checked=False, character_id=character.id: self.switch_character(character_id)
            )
            group.addAction(action)
            submenu.addAction(action)
        submenu.setToolTipsVisible(True)

    def _add_action_menu(self, menu: QMenu) -> None:
        submenu = menu.addMenu("默认动作")
        group = QActionGroup(submenu)
        group.setExclusive(True)
        for name, pet_action in self.character.actions.items():
            action = QAction(QIcon(pet_action.image), pet_action.label, submenu)
            action.setCheckable(True)
            action.setChecked(name == self.character.default_action)
            action.triggered.connect(
                lambda checked=False, action_name=name: self._set_default_action(action_name)
            )
            group.addAction(action)
            submenu.addAction(action)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu()
        header_text = self.character.name
        if self.character.title:
            header_text += f" · {self.character.title}"
        header = menu.addAction(header_text)
        header.setEnabled(False)

        open_panel_action = menu.addAction("打开陪伴面板")
        open_panel_action.triggered.connect(lambda checked=False: self.show_panel())

        menu.addSeparator()
        self._add_character_menu(menu)
        self._add_action_menu(menu)

        menu.addSeparator()
        say_action = menu.addAction("说句话")
        say_action.triggered.connect(lambda checked=False: self._on_panel_speak())
        feed_action = menu.addAction("喂食")
        feed_action.triggered.connect(lambda checked=False: self._feed_pet())
        water_action = menu.addAction("喝杯水")
        water_action.triggered.connect(lambda checked=False: self._on_drink_water())

        menu.addSeparator()
        for text, key, value in (
            ("始终置顶", "always_on_top", self._always_on_top),
            ("拖拽后落到底部", "drop_to_bottom", self._drop_to_bottom),
            ("拖拽惯性", "drag_inertia", self._drag_inertia),
            ("锁定位置", "locked", self._locked),
        ):
            action = menu.addAction(text)
            action.setCheckable(True)
            action.setChecked(value)
            action.triggered.connect(
                lambda checked=False, setting_key=key, checked_value=value: self._on_setting_changed(
                    setting_key, checked
                )
            )

        menu.addSeparator()
        if self._tray is not None:
            hide_action = menu.addAction("隐藏桌宠")
            hide_action.triggered.connect(lambda checked=False: self.hide_pet())
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(lambda checked=False: self.quit())
        menu.exec(global_pos)

    def _rebuild_tray_menu(self) -> None:
        if self._tray_menu is None:
            return
        menu = self._tray_menu
        menu.clear()

        open_action = menu.addAction("打开陪伴面板")
        open_action.triggered.connect(lambda checked=False: self.show_panel())
        say_action = menu.addAction("说句话")
        say_action.triggered.connect(lambda checked=False: self._tray_say())
        feed_action = menu.addAction("喂食")
        feed_action.triggered.connect(lambda checked=False: self._feed_pet())
        menu.addSeparator()
        self._add_character_menu(menu)
        menu.addSeparator()
        if self.pet.isVisible():
            visibility_action = menu.addAction("隐藏桌宠")
            visibility_action.triggered.connect(lambda checked=False: self.hide_pet())
        else:
            visibility_action = menu.addAction("显示桌宠")
            visibility_action.triggered.connect(lambda checked=False: self._show_pet())
        menu.addSeparator()
        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(lambda checked=False: self.quit())

    def _tray_say(self) -> None:
        if not self.pet.isVisible():
            self._show_pet()
        self._pet_click_interaction()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_panel()

    def hide_pet(self) -> None:
        if self._tray is None:
            return
        self._stop_drop_animation(snap=True)
        self._cancel_inertia()
        self._clamp_pet_position()
        self._save_position()
        self._action_timer.stop()
        self.bubble.dismiss()
        self.pet.hide()

    def _show_pet(self) -> None:
        self._restore_position()
        self.pet.show()
        self.pet.raise_()
        self._apply_action(self.current_action_name or self.character.default_action)

    def _on_about_to_quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        self._save_stats()
        self._save_hydration_state()
        self._stop_drop_animation(snap=True)
        self._cancel_inertia()
        for state in self._vitals.values():
            state.tick()
        self._save_vitals()
        self._save_position()
        self.settings.sync()
        self._tick_timer.stop()
        self._stopwatch_timer.stop()
        self._action_timer.stop()
        self._startup_greeting_timer.stop()
        self._first_run_panel_timer.stop()
        if self._tray is not None:
            self._tray.hide()

    def quit(self) -> None:
        self.pet.prepare_for_quit()
        self.panel.prepare_for_quit()
        self.app.quit()

    # ------------------------------------------------------------------
    # Panel refresh
    # ------------------------------------------------------------------
    def _focus_state(self) -> dict[str, float | int | bool | str]:
        return {
            "phase": self.focus.phase,
            "remaining": self.focus.remaining,
            "duration": self.focus.duration,
            "running": self.focus.running,
            "sessions_in_set": self.focus.sessions_in_current_set,
            "cycles": self.focus.cycles_before_long,
            "today_minutes": self._focus_minutes_today,
            "today_sessions": self._focus_sessions_today,
        }

    def _refresh_focus_state(self) -> None:
        self.panel.update_focus_state(**self._focus_state())

    def _refresh_focus_controls(self, force: bool = False) -> None:
        editable = self.focus.fresh
        if force or editable != self._focus_config_editable:
            self.panel.set_focus_config(
                self.focus.focus_minutes,
                self.focus.short_break_minutes,
                self._auto_start_focus,
                editable,
            )
            self._focus_config_editable = editable

    def _refresh_hydration_state(self) -> None:
        self.panel.update_hydration_state(
            self.hydration.cups,
            self.hydration.goal_cups,
            self.hydration.remaining(),
            self.hydration.goal_reached,
        )

    def _refresh_countdown_state(self) -> None:
        self.panel.update_countdown_state(
            self.countdown.remaining,
            self.countdown.duration,
            self.countdown.running,
        )

    def _refresh_stopwatch_state(self) -> None:
        elapsed = self.stopwatch.tick()
        self.panel.update_stopwatch_state(elapsed, self.stopwatch.running, self.stopwatch.laps)
        self._update_stopwatch_timer()

    def _refresh_stats_ui(self) -> None:
        self.panel.set_stats(
            self._focus_minutes_today,
            self.hydration.cups,
            self.hydration.goal_cups,
            self._interactions_today,
        )

    def _refresh_all_panel(self, *, force_focus_config: bool = False) -> None:
        self.panel.update_clock(datetime.now())
        self._refresh_stats_ui()
        self._refresh_vitals_ui()
        self._refresh_focus_state()
        self._refresh_focus_controls(force=force_focus_config)
        self._refresh_hydration_state()
        self._refresh_countdown_state()
        self._refresh_stopwatch_state()
        self.panel.set_pet_settings(self._settings_snapshot())

    # ------------------------------------------------------------------
    # Focus timer
    # ------------------------------------------------------------------
    def _toggle_focus(self) -> None:
        now = time.monotonic()
        if self.focus.running:
            self.focus.pause(now)
        else:
            fresh = self.focus.fresh
            phase = self.focus.phase
            self.focus.start(now)
            if fresh and phase == PomodoroTimer.PHASE_FOCUS:
                self._say(event="focus_start")
        self._refresh_focus_state()
        self._refresh_focus_controls()

    def _reset_focus(self) -> None:
        self.focus.reset()
        self._refresh_focus_state()
        self._refresh_focus_controls()

    def _skip_focus(self) -> None:
        was_running = self.focus.running
        self.focus.skip()
        if was_running and self._auto_start_focus:
            self.focus.start()
        self._refresh_focus_state()
        self._refresh_focus_controls()

    def _on_focus_config_changed(self, focus_minutes: int, break_minutes: int, auto_start: bool) -> None:
        self._auto_start_focus = bool(auto_start)
        self.settings.setValue("auto_start_focus", self._auto_start_focus)
        if not self.focus.running and (
            focus_minutes != self.focus.focus_minutes
            or break_minutes != self.focus.short_break_minutes
        ):
            self.focus.configure(
                focus_minutes=focus_minutes,
                short_break_minutes=break_minutes,
            )
            self._focus_minutes = self.focus.focus_minutes
            self._short_break_minutes = self.focus.short_break_minutes
            self.settings.setValue("focus_minutes", self._focus_minutes)
            self.settings.setValue("short_break_minutes", self._short_break_minutes)
        self._refresh_focus_state()
        self._refresh_focus_controls(force=True)

    def _on_focus_finished(self, finished_phase: str, now: float) -> None:
        if finished_phase == PomodoroTimer.PHASE_FOCUS:
            self._focus_minutes_today += self.focus.focus_minutes
            self._focus_sessions_today += 1
            self._save_stats()
            self._refresh_stats_ui()
            self.pet.celebrate("sparkles", 12)
            phrase = self._say(event="focus_done")
            self._notify("专注完成", phrase)
        else:
            phrase = self._say(event="break_done")
            self._notify("休息结束", phrase)

        if self._auto_start_focus:
            self.focus.start(now)
        self._refresh_focus_state()
        self._refresh_focus_controls()

    # ------------------------------------------------------------------
    # Hydration
    # ------------------------------------------------------------------
    def _on_drink_water(self) -> None:
        just_reached_goal = self.hydration.drink()
        self._save_hydration_state()
        self._refresh_hydration_state()
        self._refresh_stats_ui()
        if just_reached_goal:
            phrase = self._say(event="water_goal")
            self.pet.celebrate("hearts", 10)
            self._notify("喝水目标达成", phrase)

    def _on_snooze_water(self) -> None:
        self.hydration.snooze()
        self._save_hydration_state()
        self._refresh_hydration_state()

    def _confirm_clear_hydration(self) -> None:
        accepted = confirm(
            self.panel,
            "清空今日饮水",
            "确定要清空今天已记录的饮水杯数吗？\n清空后会重新开始喝水提醒计时。",
            confirm_text="清空",
            destructive=True,
        )
        if not accepted:
            return
        self.hydration.reset_today()
        self._save_hydration_state()
        self._refresh_hydration_state()
        self._refresh_stats_ui()

    def _on_water_config_changed(self, interval_minutes: int, goal_cups: int) -> None:
        if interval_minutes != self.hydration.interval_minutes:
            self.hydration.set_interval(interval_minutes)
        self.hydration.set_goal(goal_cups)
        self._water_interval = self.hydration.interval_minutes
        self._water_goal = self.hydration.goal_cups
        self.settings.setValue("water_interval", self._water_interval)
        self.settings.setValue("water_goal", self._water_goal)
        self._save_hydration_state()
        self._refresh_hydration_state()
        self._refresh_stats_ui()

    def _on_water_due(self) -> None:
        phrase = self._say(event="water")
        self._notify("喝水提醒", phrase)
        self._refresh_hydration_state()

    # ------------------------------------------------------------------
    # Countdown and stopwatch
    # ------------------------------------------------------------------
    def _toggle_countdown(self) -> None:
        if self.countdown.running:
            self.countdown.pause()
        else:
            self.countdown.start()
        self._refresh_countdown_state()

    def _reset_countdown(self) -> None:
        self.countdown.reset()
        self._refresh_countdown_state()

    def _set_countdown_duration(self, seconds: int) -> None:
        if self.countdown.running:
            return
        self.countdown.set_duration(seconds)
        self._countdown_minutes = max(1, min(180, round(seconds / 60)))
        self.settings.setValue("countdown_minutes", self._countdown_minutes)
        self.panel.set_countdown_duration(seconds)
        self._refresh_countdown_state()

    def _on_countdown_finished(self) -> None:
        phrase = self._say(event="timer_done")
        self.pet.celebrate("sparkles", 10)
        self._notify("倒计时结束", phrase)
        self._refresh_countdown_state()

    def _toggle_stopwatch(self) -> None:
        self.stopwatch.toggle()
        self._refresh_stopwatch_state()

    def _lap_stopwatch(self) -> None:
        if self.stopwatch.lap() is not None:
            self._refresh_stopwatch_state()

    def _reset_stopwatch(self) -> None:
        self.stopwatch.reset()
        self._refresh_stopwatch_state()

    def _on_stopwatch_tick(self) -> None:
        if not self.stopwatch.running:
            self._stopwatch_timer.stop()
            return
        elapsed = self.stopwatch.tick()
        if self.panel.isVisible():
            self.panel.update_stopwatch_state(elapsed, True, self.stopwatch.laps)

    def _update_stopwatch_timer(self) -> None:
        should_run = self.stopwatch.running and self.panel.isVisible()
        if should_run and not self._stopwatch_timer.isActive():
            self._stopwatch_timer.start()
        elif not should_run and self._stopwatch_timer.isActive():
            self._stopwatch_timer.stop()

    # ------------------------------------------------------------------
    # Tick loop
    # ------------------------------------------------------------------
    def _on_tick(self) -> None:
        now_datetime = datetime.now()
        now_monotonic = time.monotonic()
        now_epoch = time.time()

        today = now_datetime.date().isoformat()
        if today != self._today:
            self._today = today
            self._focus_minutes_today = 0
            self._focus_sessions_today = 0
            self._interactions_today = 0
            self._save_stats()
            self._refresh_stats_ui()

        cups_before = self.hydration.cups
        finished_focus = self.focus.tick(now_monotonic)
        if finished_focus is not None:
            self._on_focus_finished(finished_focus, now_monotonic)
        if self.countdown.tick(now_monotonic):
            self._on_countdown_finished()
        due_water = self.hydration.tick(now_epoch)
        if self.hydration.cups != cups_before:
            self._refresh_stats_ui()
        if due_water:
            self._on_water_due()
        self._save_hydration_state_if_changed()

        if self.panel.isVisible():
            self.panel.update_clock(now_datetime)
            state = self._vitals_for()
            state.tick(now_epoch)
            self.panel.set_vitals(state.mood, state.fullness)
            self._refresh_focus_state()
            self._refresh_hydration_state()
            self._refresh_countdown_state()

    # ------------------------------------------------------------------
    # Settings, statistics and maintenance
    # ------------------------------------------------------------------
    def _settings_snapshot(self) -> dict[str, object]:
        return {
            "scale": self._scale,
            "action_interval_seconds": self._action_interval_seconds,
            "always_on_top": self._always_on_top,
            "locked": self._locked,
            "drop_to_bottom": self._drop_to_bottom,
            "drag_inertia": self._drag_inertia,
            "inertia_loss": self._inertia_loss,
        }

    def _on_setting_changed(self, key: str, value: object) -> None:
        if key == "scale":
            self._set_scale(float(value))
        elif key == "action_interval_seconds":
            seconds = round(
                self._clamp(
                    float(value),
                    MIN_ACTION_INTERVAL_SECONDS,
                    MAX_ACTION_INTERVAL_SECONDS,
                )
            )
            self._action_interval_seconds = seconds
            self.settings.setValue("action_interval_seconds", seconds)
            if self.pet.isVisible() and not self._dragging:
                self._schedule_action_timer()
        elif key == "always_on_top":
            self._always_on_top = bool(value)
            self.settings.setValue("always_on_top", self._always_on_top)
            self.pet.set_always_on_top(self._always_on_top)
        elif key == "locked":
            self._locked = bool(value)
            self.settings.setValue("locked", self._locked)
            self.pet.set_locked(self._locked)
        elif key == "drop_to_bottom":
            self._drop_to_bottom = bool(value)
            self.settings.setValue("drop_to_bottom", self._drop_to_bottom)
            if not self._drop_to_bottom:
                self._inertia_resting = False
        elif key == "drag_inertia":
            self._drag_inertia = bool(value)
            self.settings.setValue("drag_inertia", self._drag_inertia)
            if not self._drag_inertia and self._inertia_active:
                self._finish_inertia()
        elif key == "inertia_loss":
            self._inertia_loss = round(
                self._clamp(float(value), MIN_INERTIA_LOSS, MAX_INERTIA_LOSS)
            )
            self.settings.setValue("inertia_loss", self._inertia_loss)
        self.panel.set_pet_settings(self._settings_snapshot())

    def _set_scale(self, scale: float) -> None:
        scale = self._clamp(scale, 0.6, 1.6)
        if abs(scale - self._scale) < 1e-4:
            self.panel.set_pet_settings(self._settings_snapshot())
            return
        old_rect = self.pet.frameGeometry()
        old_center = old_rect.center()
        old_bottom = old_rect.bottom()
        screen = self._screen_for_point(old_center)

        self._scale = scale
        self.pet.set_scale(scale)
        new_x = old_center.x() - self.pet.width() // 2
        new_y = old_bottom - self.pet.height() + 1
        if screen is not None:
            available = screen.availableGeometry()
            new_x = max(available.left(), min(new_x, available.right() - self.pet.width() + 1))
            new_y = max(available.top(), min(new_y, available.bottom() - self.pet.height() + 1))
        self.pet.move(int(new_x), int(new_y))
        self._clamp_pet_position()
        self.settings.setValue("scale", self._scale)
        self._save_position()
        self.panel.set_pet_settings(self._settings_snapshot())
        self.bubble.follow(self.pet.frameGeometry())

    def _save_stats(self) -> None:
        self.settings.setValue("stats_date", self._today)
        self.settings.setValue("stats_focus_minutes", self._focus_minutes_today)
        self.settings.setValue("stats_focus_sessions", self._focus_sessions_today)
        self.settings.setValue("stats_interactions", self._interactions_today)

    def _save_hydration_state(self) -> None:
        self.settings.setValue(
            "hydration_state",
            json.dumps(self.hydration.state().as_dict(), ensure_ascii=False),
        )
        self._last_saved_hydration = self._hydration_tuple()

    def _save_hydration_state_if_changed(self) -> None:
        if self._hydration_tuple() != self._last_saved_hydration:
            self._save_hydration_state()

    def _confirm_reset_stats(self) -> None:
        accepted = confirm(
            self.panel,
            "清空今日统计",
            "确定要清空今天的专注、饮水和互动统计吗？",
            confirm_text="清空",
            destructive=True,
        )
        if not accepted:
            return
        self._focus_minutes_today = 0
        self._focus_sessions_today = 0
        self._interactions_today = 0
        self.hydration.reset_today()
        self._save_stats()
        self._save_hydration_state()
        self._refresh_stats_ui()
        self._refresh_hydration_state()

    def _open_characters_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.characters_root)))

    def _refresh_characters(self) -> None:
        characters, warnings = load_characters(self.project_root)
        self._print_asset_warnings(warnings)
        if not characters:
            alert(
                self.panel,
                "没有可用角色",
                "没有扫描到有效的角色文件夹。请检查 characters/ 下的角色文件夹里是否有 PNG 动作图片。",
            )
            return
        current_id = self.character.id
        self.characters = characters
        self._character_map = {character.id: character for character in self.characters}
        self._load_default_action_overrides()
        for character in self.characters:
            self._ensure_vitals(character)
        new_character = self._character_map.get(current_id) or self.characters[0]
        self.panel.set_characters(self.characters, new_character.id)
        self._apply_character(new_character, announce=new_character.id != current_id)

    @staticmethod
    def _print_asset_warnings(warnings: list[str]) -> None:
        for warning in warnings:
            print(f"[desktop-pet] {warning}", file=sys.stderr)
