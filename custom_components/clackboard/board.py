"""The board's state in Home Assistant: the queue, the timer, storage, and telling entities when to update."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from homeassistant.const import STATE_ON
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time, async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DEFAULT_COLS, DEFAULT_ROWS, DOMAIN, MAX_COLS, MAX_ROWS, TIMES_UP_SECONDS
from .queue import DEFAULT_DURATION, BoardQueue, Item, TimerTurns


def compose(message: Any, transition: str | None, speed: str | None, entrance: str | None = None,
            emoji: str | None = None) -> str:
    """The string the TV parses: plain text, or JSON when it carries a grid, a transition, an entrance or an emoji style."""
    if not isinstance(message, str):
        message = json.dumps(message if isinstance(message, dict) else {"characters": message}, ensure_ascii=False)
    if not (transition or speed or entrance or emoji):
        return message
    try:
        data = json.loads(message)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        data = {"text": message} if data is None else {"characters": data}
    if transition:
        data["transition"] = transition
    if speed:
        data["speed"] = speed
    if entrance:
        data["entrance"] = entrance
    if emoji:
        data["emoji"] = emoji
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False)


class Board:
    def __init__(self, hass: HomeAssistant, entry_id: str, presence: list[str] | None = None,
                 hold_minutes: float = 0) -> None:
        self.hass = hass
        self.queue = BoardQueue()
        self.timer: dict[str, float | None] | None = None  # {"ends_at": epoch s, "paused": s left or None}
        self.turns = TimerTurns()
        self._refreshed: float | None = None
        self.current: Item | None = None
        self.rows, self.cols = DEFAULT_ROWS, DEFAULT_COLS
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry_id}")
        self._listeners: list[Callable[[], None]] = []
        self._unsub: CALLBACK_TYPE | None = None
        self._seq = 0
        self.sources: list[Any] = []  # content sources, started by __init__
        # Presence: with no sensors configured the room always counts as occupied.
        self.presence = presence or []
        self.hold = hold_minutes * 60
        self.present = True
        self._presence_unsubs: list[CALLBACK_TYPE] = []
        self._hold_unsub: CALLBACK_TYPE | None = None

    async def async_load(self) -> None:
        if data := await self._store.async_load():
            self.queue = BoardQueue.from_dict(data.get("queue", {}))
            self.timer = data.get("timer")
            self.rows = data.get("rows", DEFAULT_ROWS)
            self.cols = data.get("cols", DEFAULT_COLS)
        if self.presence:
            self._presence_unsubs.append(async_track_state_change_event(
                self.hass, self.presence, self._presence_event))
            self._check_presence(refresh=False)
        self.refresh()

    @callback
    def _presence_event(self, _event: Any) -> None:
        self._check_presence()

    @callback
    def _check_presence(self, _now: datetime | None = None, refresh: bool = True) -> None:
        """Occupied while any sensor is on, and for the hold time after the last one clears. Sensors that are
        unavailable or unknown are ignored; if none report, the room counts as occupied so the board still works."""
        if self._hold_unsub:
            self._hold_unsub()
            self._hold_unsub = None
        states = [s for e in self.presence if (s := self.hass.states.get(e)) and s.state in (STATE_ON, "off")]
        present = True
        if states and all(s.state == "off" for s in states):
            until = max(s.last_changed.timestamp() for s in states) + self.hold
            if dt_util.utcnow().timestamp() >= until:
                present = False
            else:
                self._hold_unsub = async_track_point_in_utc_time(
                    self.hass, self._check_presence, datetime.fromtimestamp(until + 0.05, timezone.utc))
        if present != self.present:
            self.present = present
            if refresh:
                self.refresh()

    @callback
    def listen(self, fn: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn)

    @callback
    def post(self, message: Any, priority: str, duration: float | None = None, item_id: str | None = None,
             transition: str | None = None, speed: str | None = None, weight: float = 1.0,
             entrance: str | None = None, name: str | None = None, emoji: str | None = None,
             rows: int | None = None, cols: int | None = None) -> None:
        # A character grid carries its own size, as it does on the TV, unless the post gives one. The size rides
        # on the item and only becomes the board's when the item shows (see refresh).
        grid = message.get("characters") if isinstance(message, dict) else message
        if isinstance(grid, list) and grid and isinstance(grid[0], list) and grid[0]:
            rows, cols = rows or min(len(grid), MAX_ROWS), cols or min(len(grid[0]), MAX_COLS)
        if item_id is None:
            self._seq += 1
            item_id = f"{priority}-{int(dt_util.utcnow().timestamp())}-{self._seq}"
        self.queue.post(Item(
            id=item_id,
            message=compose(message, transition, speed, entrance, emoji),
            priority=priority,
            duration=DEFAULT_DURATION[priority] if duration is None else duration,
            posted=dt_util.utcnow().timestamp(),
            weight=weight,
            name=name,
            rows=rows,
            cols=cols,
        ))
        self.refresh()

    @callback
    def clear(self, item_id: str | None = None) -> None:
        self.queue.clear(item_id)
        self.refresh()

    @callback
    def drop_orphans(self, source_ids: set[str]) -> None:
        if self.queue.drop(lambda i: i.id.startswith("source_") and i.id not in source_ids):
            self.refresh()

    @callback
    def set_rotation(self, rotate: bool | None = None, cadence: float | None = None) -> None:
        if rotate is not None:
            self.queue.rotate = rotate
        if cadence is not None:
            self.queue.cadence = cadence
        self.refresh()

    @callback
    def timer_command(self, action: str, duration: float | None = None) -> None:
        now = dt_util.utcnow().timestamp()
        t = self.timer
        if action == "start" and duration and duration > 0:
            self.timer = {"ends_at": now + duration, "paused": None}
        elif action == "pause" and t and t["paused"] is None and t["ends_at"] > now:
            self.timer = {"ends_at": t["ends_at"], "paused": math.ceil(t["ends_at"] - now)}
        elif action == "resume" and t and t["paused"] is not None:
            self.timer = {"ends_at": now + t["paused"], "paused": None}
        elif action == "cancel":
            self.timer = None
        self.refresh()

    @callback
    def refresh(self, _now: datetime | None = None) -> None:
        """Recompute what shows, schedule the next change, save, and update entities."""
        now = dt_util.utcnow().timestamp()
        if self.timer and self.timer["paused"] is None and now >= self.timer["ends_at"] + TIMES_UP_SECONDS:
            self.timer = None
        # Rotation stands still while the timer is up, so every ambient item still gets its full turn.
        if self.turns.up and self._refreshed is not None:
            self.queue.defer(now - self._refreshed)
        self._refreshed = now
        self.current = self.queue.current(now, alerts_only=not self.present)
        self.turns.update(now, self.timer, self.current, self.queue.cadence)
        # The item showing sets the size; one without a size keeps whatever is up, and so does an empty board.
        if self.current:
            self.rows = self.current.rows or self.rows
            self.cols = self.current.cols or self.cols
        if self._unsub:
            self._unsub()
            self._unsub = None
        times = [t for t in [self.queue.next_change(now), *self.turns.next_change(self.timer, self.queue.cadence)]
                 if t is not None and t > now]
        if self.timer and self.timer["paused"] is None:
            times.append(self.timer["ends_at"] + TIMES_UP_SECONDS)
        if times:
            self._unsub = async_track_point_in_utc_time(
                self.hass, self.refresh, datetime.fromtimestamp(min(times) + 0.05, timezone.utc))
        self._store.async_delay_save(
            lambda: {"queue": self.queue.as_dict(), "timer": self.timer, "rows": self.rows, "cols": self.cols}, 1)
        for fn in list(self._listeners):
            fn()

    @callback
    def shutdown(self) -> None:
        for unsub in self._presence_unsubs:
            unsub()
        if self._hold_unsub:
            self._hold_unsub()
            self._hold_unsub = None
        if self._unsub:
            self._unsub()
            self._unsub = None
