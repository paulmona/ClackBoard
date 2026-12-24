"""What the board shows: a priority queue with rotation, free of Home Assistant so it tests on its own.

alert   shows at once, newest first, until its duration runs out.
normal  waits its turn, shows once for its duration, then goes.
ambient rotates whenever nothing else is queued, until cleared, replaced or expired; each item shows for
        the cadence times its weight.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

ALERT, NORMAL, AMBIENT = "alert", "normal", "ambient"
PRIORITIES = (ALERT, NORMAL, AMBIENT)
DEFAULT_DURATION = {ALERT: 60.0, NORMAL: 120.0, AMBIENT: None}


@dataclass
class Item:
    id: str
    message: str
    priority: str
    duration: float | None
    posted: float
    shown_at: float | None = None
    weight: float = 1.0
    name: str | None = None  # what the board sensor's state shows instead of the id, e.g. a source's title
    rows: int | None = None  # the board's size while this item shows; None keeps the size already up
    cols: int | None = None

    def expires(self) -> float | None:
        if self.duration is None:
            return None
        if self.priority == NORMAL:
            return None if self.shown_at is None else self.shown_at + self.duration
        return self.posted + self.duration


@dataclass
class BoardQueue:
    cadence: float = 60.0
    rotate: bool = True
    items: list[Item] = field(default_factory=list)
    rot_index: int = 0
    rot_at: float | None = None  # when the current ambient item came up; None while something else shows

    def post(self, item: Item) -> None:
        """Add an item, or replace the one with the same id in place (ambient keeps its rotation slot).

        A normal item posted again with the same message keeps its clock, so an automation re-posting it does not
        keep it up forever; a new message gets its full duration."""
        for i, old in enumerate(self.items):
            if old.id == item.id:
                if (old.priority == item.priority == NORMAL and old.shown_at is not None
                        and old.message == item.message):
                    item.shown_at = old.shown_at
                self.items[i] = item
                return
        self.items.append(item)

    def clear(self, item_id: str | None = None) -> bool:
        before = len(self.items)
        self.items = [i for i in self.items if item_id is not None and i.id != item_id]
        return len(self.items) != before

    def drop(self, matches) -> bool:
        before = len(self.items)
        self.items = [i for i in self.items if not matches(i)]
        return len(self.items) != before

    def _expire(self, now: float) -> None:
        self.items = [i for i in self.items if (e := i.expires()) is None or e > now]

    def _of(self, priority: str) -> list[Item]:
        return [i for i in self.items if i.priority == priority]

    def current(self, now: float, alerts_only: bool = False) -> Item | None:
        """The item to show at `now`. Advances rotation and starts normal items' clocks.

        alerts_only is for an empty room: normal items keep their turn and ambient rotation restarts later."""
        self._expire(now)
        if alerts := self._of(ALERT):
            self.rot_at = None
            return max(alerts, key=lambda i: i.posted)
        if alerts_only:
            self.rot_at = None
            return None
        if normals := self._of(NORMAL):
            self.rot_at = None
            if normals[0].shown_at is None:
                normals[0].shown_at = now
            return normals[0]
        ambient = self._of(AMBIENT)
        if not ambient:
            self.rot_at = None
            return None
        if self.rot_at is None:
            self.rot_at = now
        elif self.rotate and len(ambient) > 1 and self.cadence > 0:
            while now - self.rot_at >= (dwell := self._dwell(ambient[self.rot_index % len(ambient)])):
                self.rot_at += dwell
                self.rot_index += 1
        return ambient[self.rot_index % len(ambient)]

    def defer(self, seconds: float) -> None:
        """Hold ambient rotation still for time the board spent on something else (the timer's turn)."""
        if self.rot_at is not None:
            self.rot_at += seconds

    def _dwell(self, item: Item) -> float:
        return self.cadence * max(item.weight, 0.1)

    def next_change(self, now: float) -> float | None:
        """When current() may next return something different, or None if only a post can change it."""
        times = [e for i in self.items if (e := i.expires()) is not None]
        ambient = self._of(AMBIENT)
        if self.rot_at is not None and self.rotate and len(ambient) > 1 and self.cadence > 0:
            times.append(self.rot_at + self._dwell(ambient[self.rot_index % len(ambient)]))
        later = [t for t in times if t > now]
        return min(later) if later else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "cadence": self.cadence,
            "rotate": self.rotate,
            "items": [asdict(i) for i in self.items],
            "rot_index": self.rot_index,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BoardQueue:
        return cls(
            cadence=float(data.get("cadence", 60.0)),
            rotate=bool(data.get("rotate", True)),
            items=[Item(**i) for i in data.get("items", [])],
            rot_index=int(data.get("rot_index", 0)),
        )


TURN_SECONDS = 15.0  # longest turn a running timer, or the content, gets before the other
FINAL_SECONDS = 60.0  # the timer stays up for its last minute


@dataclass
class TimerTurns:
    """Whether a timer or the content underneath is up. They take turns, so neither hides the other.

    The timer is up on its own when there is no content, and for its last minute and TIME'S UP. An alert shows
    straight away and the timer waits for it."""

    up: bool = False
    since: float | None = None  # when this turn began; None while they are not taking turns

    def update(self, now: float, timer: dict[str, float | None] | None, content: Item | None, cadence: float) -> bool:
        if timer is None:
            self.up, self.since = False, None
        elif content is None or self._final(now, timer):
            self.up, self.since = True, None
        elif content.priority == ALERT:
            self.up, self.since = False, None
        elif self.since is None:
            # Whatever was not up goes first: a new timer over content, or new content over a timer.
            self.up, self.since = not self.up, now
        else:
            while now - self.since >= (turn := self.turn(cadence)):
                self.since += turn
                self.up = not self.up
        return self.up

    def next_change(self, timer: dict[str, float | None] | None, cadence: float) -> list[float]:
        times = [self.since + self.turn(cadence)] if self.since is not None else []
        if timer and timer["paused"] is None:
            times.append(timer["ends_at"] - FINAL_SECONDS)
        return times

    @staticmethod
    def turn(cadence: float) -> float:
        return min(cadence, TURN_SECONDS) if cadence > 0 else TURN_SECONDS

    @staticmethod
    def _final(now: float, timer: dict[str, float | None]) -> bool:
        return timer["paused"] is None and now >= timer["ends_at"] - FINAL_SECONDS
