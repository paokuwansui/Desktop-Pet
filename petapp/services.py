"""Time-tracking services with no Qt dependencies.

Keeping the timer logic here makes it easy to test and keeps the widgets
focused on presentation.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any


def format_countdown(seconds: float) -> str:
    """Format seconds for a countdown, rounding up so 00:00 means finished."""

    whole = max(0, math.ceil(max(0.0, seconds) - 1e-9))
    hours, remainder = divmod(whole, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_compact_seconds(seconds: float) -> str:
    """Format a duration, showing hours only when needed."""

    whole = max(0, math.ceil(max(0.0, seconds) - 1e-9))
    hours, remainder = divmod(whole, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_stopwatch(seconds: float) -> str:
    """Format elapsed time with centiseconds."""

    total_centiseconds = max(0, int(seconds * 100))
    hours, remainder = divmod(total_centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    secs, centiseconds = divmod(remainder, 100)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}.{centiseconds:02d}"
    return f"{minutes:02d}:{secs:02d}.{centiseconds:02d}"


class CountdownTimer:
    """A pausable countdown clock driven by a monotonic clock."""

    def __init__(self, duration_seconds: float, *, now: float | None = None) -> None:
        self.duration = max(0.0, float(duration_seconds))
        self.remaining = self.duration
        self.running = False
        self._last = time.monotonic() if now is None else now
        self._completed_pending = False

    def _now(self, now: float | None) -> float:
        return time.monotonic() if now is None else now

    def _sync(self, now: float | None = None) -> None:
        now = self._now(now)
        if not self.running:
            self._last = now
            return
        elapsed = max(0.0, now - self._last)
        self._last = now
        if elapsed <= 0:
            return
        self.remaining = max(0.0, self.remaining - elapsed)
        if self.remaining <= 0:
            self.remaining = 0.0
            self.running = False
            self._completed_pending = True

    def start(self, now: float | None = None) -> None:
        if self.running:
            return
        if self.remaining <= 0:
            self.remaining = self.duration
            self._completed_pending = False
        self._last = self._now(now)
        self.running = True

    def pause(self, now: float | None = None) -> None:
        if not self.running:
            return
        self._sync(now)
        self.running = False

    def reset(self, duration_seconds: float | None = None, *, now: float | None = None) -> None:
        if duration_seconds is not None:
            self.duration = max(0.0, float(duration_seconds))
        self.remaining = self.duration
        self.running = False
        self._completed_pending = False
        self._last = self._now(now)

    def set_duration(self, duration_seconds: float, *, now: float | None = None) -> None:
        if self.running:
            raise RuntimeError("Cannot change the duration while the timer is running.")
        self.reset(duration_seconds, now=now)

    def tick(self, now: float | None = None) -> bool:
        """Advance the timer and return True exactly once on completion."""

        self._sync(now)
        if self._completed_pending:
            self._completed_pending = False
            return True
        return False

    @property
    def progress(self) -> float:
        if self.duration <= 0:
            return 1.0
        return min(1.0, max(0.0, 1.0 - self.remaining / self.duration))

    @property
    def fresh(self) -> bool:
        return not self.running and abs(self.remaining - self.duration) < 1e-6


class PomodoroTimer:
    """A focus/break cycle timer based on :class:`CountdownTimer`."""

    PHASE_FOCUS = "focus"
    PHASE_SHORT_BREAK = "short_break"
    PHASE_LONG_BREAK = "long_break"

    def __init__(
        self,
        focus_minutes: int = 25,
        short_break_minutes: int = 5,
        long_break_minutes: int = 15,
        cycles_before_long: int = 4,
        *,
        now: float | None = None,
    ) -> None:
        self.focus_minutes = max(1, int(focus_minutes))
        self.short_break_minutes = max(1, int(short_break_minutes))
        self.long_break_minutes = max(1, int(long_break_minutes))
        self.cycles_before_long = max(1, int(cycles_before_long))
        self.phase = self.PHASE_FOCUS
        self.completed_focus = 0
        self._countdown = CountdownTimer(self._phase_duration(), now=now)

    def _phase_duration(self) -> float:
        if self.phase == self.PHASE_FOCUS:
            return self.focus_minutes * 60.0
        if self.phase == self.PHASE_LONG_BREAK:
            return self.long_break_minutes * 60.0
        return self.short_break_minutes * 60.0

    def _load_phase(self, now: float | None = None) -> None:
        self._countdown.reset(self._phase_duration(), now=now)

    def _advance(self, *, completed_focus: bool) -> None:
        if self.phase == self.PHASE_FOCUS:
            if completed_focus:
                self.completed_focus += 1
                if self.completed_focus % self.cycles_before_long == 0:
                    self.phase = self.PHASE_LONG_BREAK
                else:
                    self.phase = self.PHASE_SHORT_BREAK
            else:
                self.phase = self.PHASE_SHORT_BREAK
        else:
            self.phase = self.PHASE_FOCUS

    def start(self, now: float | None = None) -> None:
        self._countdown.start(now)

    def pause(self, now: float | None = None) -> None:
        self._countdown.pause(now)

    def reset(self, now: float | None = None) -> None:
        self.phase = self.PHASE_FOCUS
        self.completed_focus = 0
        self._load_phase(now)

    def skip(self, now: float | None = None) -> str:
        self._countdown.running = False
        self._advance(completed_focus=False)
        self._load_phase(now)
        return self.phase

    def configure(
        self,
        *,
        focus_minutes: int,
        short_break_minutes: int,
        long_break_minutes: int | None = None,
        cycles_before_long: int | None = None,
        now: float | None = None,
    ) -> None:
        if self._countdown.running:
            raise RuntimeError("Cannot reconfigure the pomodoro while it is running.")
        self.focus_minutes = max(1, int(focus_minutes))
        self.short_break_minutes = max(1, int(short_break_minutes))
        if long_break_minutes is not None:
            self.long_break_minutes = max(1, int(long_break_minutes))
        if cycles_before_long is not None:
            self.cycles_before_long = max(1, int(cycles_before_long))
        self.phase = self.PHASE_FOCUS
        self.completed_focus = 0
        self._load_phase(now)

    def tick(self, now: float | None = None) -> str | None:
        """Advance and return the phase that just completed, or None."""

        if not self._countdown.tick(now):
            return None
        finished_phase = self.phase
        self._advance(completed_focus=finished_phase == self.PHASE_FOCUS)
        self._load_phase(now)
        return finished_phase

    @property
    def running(self) -> bool:
        return self._countdown.running

    @property
    def remaining(self) -> float:
        return self._countdown.remaining

    @property
    def duration(self) -> float:
        return self._countdown.duration

    @property
    def progress(self) -> float:
        return self._countdown.progress

    @property
    def fresh(self) -> bool:
        return self._countdown.fresh

    @property
    def sessions_in_current_set(self) -> int:
        if self.phase == self.PHASE_LONG_BREAK:
            return self.cycles_before_long
        return self.completed_focus % self.cycles_before_long


class Stopwatch:
    """A simple stopwatch with cumulative lap records."""

    def __init__(self, *, now: float | None = None) -> None:
        self._elapsed = 0.0
        self._last = time.monotonic() if now is None else now
        self.running = False
        self.laps: list[float] = []

    def _sync(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        if self.running:
            self._elapsed += max(0.0, now - self._last)
        self._last = now

    def start(self, now: float | None = None) -> None:
        if self.running:
            return
        self._last = time.monotonic() if now is None else now
        self.running = True

    def pause(self, now: float | None = None) -> None:
        if not self.running:
            return
        self._sync(now)
        self.running = False

    def toggle(self, now: float | None = None) -> None:
        if self.running:
            self.pause(now)
        else:
            self.start(now)

    def reset(self) -> None:
        self._elapsed = 0.0
        self.running = False
        self.laps.clear()
        self._last = time.monotonic()

    def tick(self, now: float | None = None) -> float:
        self._sync(now)
        return self._elapsed

    def lap(self, now: float | None = None) -> float | None:
        if not self.running:
            return None
        self._sync(now)
        self.laps.append(self._elapsed)
        return self._elapsed

    @property
    def elapsed(self) -> float:
        return self._elapsed


@dataclass
class HydrationState:
    cups: int
    date: str
    next_due: float

    def as_dict(self) -> dict[str, Any]:
        return {"cups": self.cups, "date": self.date, "next_due": self.next_due}


class HydrationTracker:
    """Daily water count plus a wall-clock reminder timer."""

    def __init__(
        self,
        goal_cups: int = 8,
        interval_minutes: int = 45,
        *,
        cups: int = 0,
        state_date: str | None = None,
        next_due: float | None = None,
        now: float | None = None,
    ) -> None:
        current = time.time() if now is None else now
        self.goal_cups = max(1, min(30, int(goal_cups)))
        self.interval_minutes = max(5, min(240, int(interval_minutes)))
        self._date = state_date or self._local_date(current)
        self.cups = max(0, int(cups))
        if self._date != self._local_date(current):
            self.cups = 0
            self._date = self._local_date(current)
            self.next_due = current + self.interval_seconds
        elif next_due is None or next_due <= 0:
            self.next_due = current + self.interval_seconds
        else:
            self.next_due = float(next_due)

    @staticmethod
    def _local_date(timestamp: float) -> str:
        return datetime.fromtimestamp(timestamp).date().isoformat()

    @property
    def interval_seconds(self) -> float:
        return self.interval_minutes * 60.0

    @property
    def date(self) -> str:
        return self._date

    @property
    def progress(self) -> float:
        return min(1.0, self.cups / self.goal_cups)

    @property
    def goal_reached(self) -> bool:
        return self.cups >= self.goal_cups

    def _rollover(self, now: float) -> None:
        today = self._local_date(now)
        if today != self._date:
            self.cups = 0
            self._date = today
            self.next_due = now + self.interval_seconds

    def rollover(self, now: float | None = None) -> bool:
        """Reset the daily cup count after midnight and return whether it reset."""

        current = time.time() if now is None else now
        previous_date = self._date
        self._rollover(current)
        return self._date != previous_date

    def reset_today(self, now: float | None = None) -> None:
        """Clear today's cups and restart the reminder interval."""

        current = time.time() if now is None else now
        self._rollover(current)
        self.cups = 0
        self.next_due = current + self.interval_seconds

    def tick(self, now: float | None = None) -> bool:
        current = time.time() if now is None else now
        self._rollover(current)
        if current >= self.next_due:
            self.next_due = current + self.interval_seconds
            return True
        return False

    def drink(self, now: float | None = None) -> bool:
        """Record one cup and return True when the goal was just reached."""

        current = time.time() if now is None else now
        self._rollover(current)
        was_reached = self.goal_reached
        self.cups += 1
        self.next_due = current + self.interval_seconds
        return not was_reached and self.goal_reached

    def snooze(self, now: float | None = None, minutes: int = 10) -> None:
        current = time.time() if now is None else now
        self._rollover(current)
        self.next_due = current + max(1, int(minutes)) * 60.0

    def set_interval(self, minutes: int, now: float | None = None) -> None:
        current = time.time() if now is None else now
        self.interval_minutes = max(5, min(240, int(minutes)))
        self.next_due = current + self.interval_seconds

    def set_goal(self, cups: int) -> None:
        self.goal_cups = max(1, min(30, int(cups)))

    def remaining(self, now: float | None = None) -> float:
        current = time.time() if now is None else now
        return max(0.0, self.next_due - current)

    def state(self) -> HydrationState:
        return HydrationState(cups=self.cups, date=self._date, next_due=self.next_due)


MOOD_MAX = 100.0
FULLNESS_MAX = 100.0
INITIAL_MOOD = 50.0
INITIAL_FULLNESS = 70.0
MOOD_DECAY_PER_HOUR = 1.0
FULLNESS_DECAY_PER_HOUR = 2.0
FEED_FULLNESS_GAIN = 30.0
FEED_MOOD_GAIN = 1.0
PET_MOOD_GAIN = 1.0


class PetVitals:
    """Mood and fullness for one character.

    Both values decrease with real elapsed time, including while the
    application is closed. Interactions and feeding raise them again.
    """

    def __init__(
        self,
        *,
        mood: float = INITIAL_MOOD,
        fullness: float = INITIAL_FULLNESS,
        updated_at: float | None = None,
        now: float | None = None,
    ) -> None:
        current = time.time() if now is None else float(now)
        self.mood = max(0.0, min(MOOD_MAX, float(mood)))
        self.fullness = max(0.0, min(FULLNESS_MAX, float(fullness)))
        self.updated_at = current if updated_at is None else float(updated_at)
        self._sync(current)

    @classmethod
    def from_state(cls, value: Any, *, now: float | None = None) -> PetVitals:
        current = time.time() if now is None else float(now)
        if not isinstance(value, dict):
            return cls(now=current)
        state = dict(value)
        if "mood" not in state and "affection" in state:
            # Migrate values saved by versions that called this stat 好感度.
            state["mood"] = state["affection"]

        def number(key: str, fallback: float) -> float:
            raw = state.get(key, fallback)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return float(raw)
            return fallback

        upd_at = state.get("updated_at")
        return cls(
            mood=number("mood", INITIAL_MOOD),
            fullness=number("fullness", INITIAL_FULLNESS),
            updated_at=(
                float(upd_at)
                if isinstance(upd_at, (int, float)) and not isinstance(upd_at, bool)
                else current
            ),
            now=current,
        )

    def _sync(self, now: float) -> None:
        elapsed = max(0.0, now - self.updated_at)
        self.mood = max(
            0.0,
            self.mood - elapsed * MOOD_DECAY_PER_HOUR / 3600.0,
        )
        self.fullness = max(
            0.0,
            self.fullness - elapsed * FULLNESS_DECAY_PER_HOUR / 3600.0,
        )
        self.updated_at = now

    def tick(self, now: float | None = None) -> None:
        self._sync(time.time() if now is None else float(now))

    def pet(self, now: float | None = None, amount: float = PET_MOOD_GAIN) -> float:
        self._sync(time.time() if now is None else float(now))
        self.mood = min(MOOD_MAX, self.mood + max(0.0, float(amount)))
        return self.mood

    def feed(self, now: float | None = None, amount: float = FEED_FULLNESS_GAIN) -> float:
        """Add fullness and return the amount actually gained (0 when full)."""

        self._sync(time.time() if now is None else float(now))
        before = self.fullness
        self.fullness = min(FULLNESS_MAX, self.fullness + max(0.0, float(amount)))
        gained = self.fullness - before
        if gained > 0.01:
            self.mood = min(MOOD_MAX, self.mood + FEED_MOOD_GAIN)
            return gained
        return 0.0

    def as_dict(self) -> dict[str, float]:
        return {
            "mood": round(self.mood, 3),
            "fullness": round(self.fullness, 3),
            "updated_at": self.updated_at,
        }
