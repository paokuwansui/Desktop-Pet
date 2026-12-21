"""Discover character folders under characters/ and load their action images."""

from __future__ import annotations

import json
import random
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image as PillowImage
from PyQt6.QtGui import QImage, QPixmap

IMAGE_EXTENSIONS = {
    ".png",
    ".webp",
    ".gif",
    ".jpg",
    ".jpeg",
    ".bmp",
    ".tif",
    ".tiff",
}

# Known English and Chinese action names, used for labels, ordering and sensible
# default durations. Unknown filenames still work; they simply use fallbacks.
ACTION_ALIASES = {
    "站立": "stand",
    "待机": "idle",
    "坐下": "sit",
    "睡觉": "sleep",
    "开心": "happy",
    "散步": "walk",
    "挥手": "wave",
    "伸懒腰": "stretch",
    "玩耍": "play",
    "吃饭": "eat",
    "看书": "read",
    "写字": "write",
    "休息": "rest",
}

PREFERRED_ACTION_ORDER = [
    "stand",
    "idle",
    "sit",
    "sleep",
    "happy",
    "walk",
    "wave",
    "stretch",
    "play",
    "eat",
    "read",
    "write",
    "rest",
]

DEFAULT_ACTION_LABELS = {
    "stand": "站立",
    "idle": "待机",
    "sit": "坐下",
    "sleep": "睡觉",
    "happy": "开心",
    "walk": "散步",
    "wave": "挥手",
    "stretch": "伸懒腰",
    "play": "玩耍",
    "eat": "吃饭",
    "read": "看书",
    "write": "写字",
    "rest": "休息",
}

DEFAULT_ACTION_WEIGHTS: dict[str, float] = {
    "stand": 4.0,
    "idle": 4.0,
    "sit": 3.0,
    "sleep": 1.2,
    "happy": 1.6,
    "walk": 2.0,
    "wave": 1.0,
    "stretch": 1.0,
    "eat": 1.0,
    "read": 1.2,
    "write": 1.2,
    "rest": 1.4,
}

CHARACTERS_DIRNAME = "characters"
DEFAULT_ACTION_INTERVAL_SECONDS = 600
MIN_ACTION_INTERVAL_SECONDS = 2
MAX_ACTION_INTERVAL_SECONDS = 60 * 60
DEFAULT_INERTIA_LOSS = 50
MIN_INERTIA_LOSS = 20
MAX_INERTIA_LOSS = 90


@dataclass
class Action:
    """One static action image."""

    name: str
    label: str
    image: QPixmap
    weight: float


@dataclass
class Character:
    id: str
    name: str
    title: str
    greeting: str
    phrases: list[str]
    event_phrases: dict[str, list[str]]
    actions: dict[str, Action]
    default_action: str
    accent: str
    folder: Path
    _last_phrase: str | None = field(default=None, repr=False)

    def action_names(self) -> list[str]:
        return list(self.actions.keys())

    def choose_action(
        self,
        avoid: str | None = None,
        *,
        exclude_default: bool = False,
        rng: random.Random | None = None,
    ) -> str:
        """Pick a weighted action.

        ``exclude_default`` is used for the idle random actions; the default
        action is reserved for interaction and startup.
        """

        rng = rng or random
        names = [
            name
            for name in self.actions
            if name != avoid and not (exclude_default and name == self.default_action)
        ]
        if not names:
            names = [
                name
                for name in self.actions
                if not (exclude_default and name == self.default_action)
            ]
        if not names:
            names = [name for name in self.actions if name != avoid] or list(self.actions)
        weights = [max(0.01, self.actions[name].weight) for name in names]
        return rng.choices(names, weights=weights, k=1)[0]

    def has_other_actions(self) -> bool:
        return any(name != self.default_action for name in self.actions)

    def choose_phrase(
        self,
        event: str | None = None,
        rng: random.Random | None = None,
    ) -> str:
        rng = rng or random
        pool = list(self.event_phrases.get(event, [])) if event else []
        if not pool:
            pool = list(self.phrases) or [self.greeting or f"你好，我是 {self.name}。"]

        if len(pool) > 1 and self._last_phrase in pool:
            pool = [phrase for phrase in pool if phrase != self._last_phrase] or pool
        choice = rng.choice(pool)
        self._last_phrase = choice
        return choice


def _natural_key(value: str) -> list[Any]:
    return [
        (0, int(part)) if part.isdigit() else (1, part.lower())
        for part in re.split(r"(\d+)", value)
    ]


def _read_config(folder: Path, warnings: list[str]) -> dict[str, Any]:
    config_path = folder / "config.json"
    if not config_path.is_file():
        config_path = folder / "config"
    if not config_path.is_file():
        return {}

    try:
        with config_path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        warnings.append(f"{folder.name}: could not read {config_path.name}: {exc}")
        return {}
    if not isinstance(value, dict):
        warnings.append(f"{folder.name}: {config_path.name} must contain a JSON object")
        return {}
    return value


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _event_phrases(value: Any) -> dict[str, list[str]]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, list[str]] = {}
    for key, phrases in value.items():
        if isinstance(key, str):
            cleaned = _string_list(phrases)
            if cleaned:
                result[key] = cleaned
    return result


def _positive_float(value: Any, fallback: float) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return float(value)
    return fallback


def _canonical_action_name(name: str) -> str:
    return ACTION_ALIASES.get(name, name)


def _action_sort_key(name: str) -> tuple[int, str]:
    canonical = _canonical_action_name(name)
    try:
        return PREFERRED_ACTION_ORDER.index(canonical), name
    except ValueError:
        return len(PREFERRED_ACTION_ORDER), name


def _image_files(directory: Path) -> list[Path]:
    try:
        files = [
            path
            for path in directory.iterdir()
            if path.is_file()
            and not path.name.startswith(".")
            and path.suffix.lower() in IMAGE_EXTENSIONS
        ]
    except OSError:
        return []
    return sorted(files, key=lambda path: _natural_key(path.name))


def _load_action_image(path: Path) -> QPixmap:
    """Load the first frame of an image file as a static QPixmap."""

    with PillowImage.open(path) as image:
        rgba = image.convert("RGBA")
        data = rgba.tobytes("raw", "RGBA")
        image_data = QImage(
            data,
            rgba.width,
            rgba.height,
            rgba.width * 4,
            QImage.Format.Format_RGBA8888,
        ).copy()
        return QPixmap.fromImage(image_data)


def _collect_action_sources(folder: Path) -> list[tuple[str, Path]]:
    """Find action images directly in the folder, with legacy folders as fallback."""

    direct = _image_files(folder)
    if direct:
        return sorted(
            ((path.stem, path) for path in direct),
            key=lambda item: _action_sort_key(item[0]),
        )

    sources: list[tuple[str, Path]] = []
    try:
        children = sorted(folder.iterdir(), key=lambda path: _action_sort_key(path.name))
    except OSError:
        return []
    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        files = _image_files(child)
        if files:
            # Old multi-frame character folders remain readable: their first
            # frame is used as a static action image.
            sources.append((child.name, files[0]))
    return sources


def _resolve_default_action(actions: dict[str, Action], value: Any) -> str:
    if isinstance(value, str) and value.strip():
        configured = value.strip()
        if configured in actions:
            return configured
        stem = Path(configured).stem
        if stem in actions:
            return stem
        canonical = _canonical_action_name(configured)
        for name in actions:
            if _canonical_action_name(name) == canonical:
                return name

    for preferred in ("stand", "idle"):
        for name in actions:
            if _canonical_action_name(name) == preferred:
                return name
    return next(iter(actions))


def _load_character(folder: Path, warnings: list[str]) -> Character | None:
    config = _read_config(folder, warnings)
    sources = _collect_action_sources(folder)
    if not sources:
        return None

    action_weights = (
        config.get("action_weights")
        if isinstance(config.get("action_weights"), dict)
        else {}
    )
    action_labels = (
        config.get("action_labels")
        if isinstance(config.get("action_labels"), dict)
        else {}
    )

    actions: dict[str, Action] = {}
    for name, image_path in sources:
        if name in actions:
            warnings.append(f"{folder.name}: duplicate action '{name}' ignored ({image_path.name})")
            continue
        canonical = _canonical_action_name(name)
        label_value = action_labels.get(name)
        label = (
            label_value.strip()
            if isinstance(label_value, str) and label_value.strip()
            else DEFAULT_ACTION_LABELS.get(
                name,
                DEFAULT_ACTION_LABELS.get(canonical, name.replace("_", " ").title()),
            )
        )
        weight = _positive_float(
            action_weights.get(name),
            DEFAULT_ACTION_WEIGHTS.get(name, DEFAULT_ACTION_WEIGHTS.get(canonical, 1.0)),
        )
        try:
            image = _load_action_image(image_path)
        except (OSError, ValueError) as exc:  # Pillow raises image-specific errors.
            warnings.append(f"{folder.name}/{name}: could not load {image_path.name}: {exc}")
            continue
        if image.isNull():
            warnings.append(f"{folder.name}/{name}: decoded to an empty image")
            continue

        actions[name] = Action(
            name=name,
            label=label,
            image=image,
            weight=max(0.01, weight),
        )

    if not actions:
        return None

    name_value = config.get("name") or config.get("display_name")
    name = name_value.strip() if isinstance(name_value, str) and name_value.strip() else folder.name
    title_value = config.get("title")
    title = title_value.strip() if isinstance(title_value, str) else ""
    phrases = _string_list(config.get("phrases"))
    greeting_value = config.get("greeting")
    greeting = greeting_value.strip() if isinstance(greeting_value, str) and greeting_value.strip() else ""
    if not greeting:
        greeting = phrases[0] if phrases else f"你好，我是 {name}。"

    default_action = _resolve_default_action(actions, config.get("default_action"))
    accent_value = config.get("accent_color")
    accent = accent_value if isinstance(accent_value, str) and accent_value.startswith("#") else "#FF8FB1"

    return Character(
        id=folder.name,
        name=name,
        title=title,
        greeting=greeting,
        phrases=phrases,
        event_phrases=_event_phrases(config.get("event_phrases")),
        actions=actions,
        default_action=default_action,
        accent=accent,
        folder=folder,
    )


def characters_directory(project_root: Path) -> Path:
    """Return the single parent directory that holds all character folders."""

    return project_root / CHARACTERS_DIRNAME


def load_characters(project_root: Path) -> tuple[list[Character], list[str]]:
    """Load all valid character folders directly below ``project_root/characters``.

    A folder becomes a character when it contains action images (``stand.png``,
    ``sit.png``, ``站立.png`` ...). Older character folders with one sub-folder
    per action are still accepted, using each sub-folder's first image as the
    action image. A single PNG image is enough; ``config.json`` is optional.
    """

    characters: list[Character] = []
    warnings: list[str] = []
    root = characters_directory(project_root)
    try:
        children: Iterable[Path] = sorted(root.iterdir(), key=lambda path: path.name.lower())
    except OSError as exc:
        return [], [f"Could not scan {root}: {exc}"]

    for folder in children:
        if not folder.is_dir():
            continue
        if folder.name.startswith("."):
            continue
        try:
            character = _load_character(folder, warnings)
        except OSError as exc:
            warnings.append(f"{folder.name}: could not scan character folder: {exc}")
            continue
        if character is not None:
            characters.append(character)
    return characters, warnings
