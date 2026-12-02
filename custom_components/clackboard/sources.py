"""Content sources: each config subentry turns some Home Assistant data into a queue item."""

from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, State, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from . import formatting as fmt
from .board import Board
from .queue import AMBIENT
from .quotes import QUOTES

_LOGGER = logging.getLogger(__name__)

STOPPED_GRACE = 30  # seconds after playback stops before now playing leaves the queue


def _time(v: str | None) -> time | None:
    return dt_util.parse_time(v) if v else None


class Source:
    kind = ""
    emoji_line = 0  # which board line the emoji goes in front of

    def __init__(self, hass: HomeAssistant, board: Board, subentry: ConfigSubentry) -> None:
        self.hass = hass
        self.board = board
        self.data: dict[str, Any] = dict(subentry.data)
        self.item_id = f"source_{subentry.subentry_id}"
        self.name = subentry.title
        self._unsubs: list[CALLBACK_TYPE] = []
        self._text: str | None = None
        # Unknown at start: the board may have restored this source's item from storage, so the first
        # update with nothing to show must clear it.
        self._posted: str | None = ""

    async def async_start(self) -> None:
        for key in ("active_from", "active_to"):
            if t := _time(self.data.get(key)):
                self._unsubs.append(async_track_time_change(
                    self.hass, self._window_edge, hour=t.hour, minute=t.minute, second=t.second))
        if hide := self.data.get("hide_when"):
            self._unsubs.append(async_track_state_change_event(self.hass, [hide], self._hide_changed))
        self.listen()
        await self.async_update()
        self._apply()

    @callback
    def _hide_changed(self, _event: Event[EventStateChangedData]) -> None:
        self._apply()

    def emoji(self) -> str | None:
        return self.data.get("emoji_char") or fmt.DEFAULT_EMOJI.get(self.kind)

    @callback
    def _window_edge(self, _now: datetime) -> None:
        self._apply()

    @callback
    def stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self.board.clear(self.item_id)

    def listen(self) -> None:
        """Subscribe to whatever should trigger async_update."""

    async def async_update(self, *_: Any) -> None:
        """Recompute the text and publish it."""

    def _active(self) -> bool:
        if (hide := self.data.get("hide_when")) and self.hass.states.is_state(hide, "on"):
            return False
        start, end = _time(self.data.get("active_from")), _time(self.data.get("active_to"))
        if not (start and end):
            return True
        now = dt_util.now().time()
        return start <= now < end if start <= end else now >= start or now < end

    @callback
    def publish(self, text: str | None) -> None:
        if text and self.data.get("emoji"):
            text = fmt.with_emoji(text, self.emoji(), self.emoji_line)
        self._text = text
        self._apply()

    @callback
    def _apply(self) -> None:
        if self._text and self._active():
            # Unchanged text is not posted again, so a normal or alert source does not repeat itself.
            if self._text != self._posted:
                self.board.post(self._text, self.data.get("priority", AMBIENT), item_id=self.item_id,
                                weight=float(self.data.get("weight", 1)), name=self.name)
                self._posted = self._text
        elif self._posted is not None:
            self.board.clear(self.item_id)
            self._posted = None

    def every(self, interval: timedelta) -> None:
        self._unsubs.append(async_track_time_interval(self.hass, self.async_update, interval))

    def on_change(self, entities: list[str]) -> None:
        self._unsubs.append(async_track_state_change_event(self.hass, entities, self.async_update))

    def at_midnight(self) -> None:
        self._unsubs.append(async_track_time_change(self.hass, self.async_update, hour=0, minute=0, second=5))


class WeatherSource(Source):
    kind = "weather"
    emoji_line = 1  # the condition
    _condition = ""

    def emoji(self) -> str | None:
        return self.data.get("emoji_char") or fmt.WEATHER_EMOJI.get(self._condition)

    def listen(self) -> None:
        self.on_change([self.data["entity_id"]])
        self.every(timedelta(minutes=30))

    async def async_update(self, *_: Any) -> None:
        entity = self.data["entity_id"]
        st = self.hass.states.get(entity)
        if st is None or st.state in ("unknown", "unavailable"):
            return self.publish(None)
        high = low = None
        try:
            resp = await self.hass.services.async_call(
                "weather", "get_forecasts", {"entity_id": entity, "type": "daily"},
                blocking=True, return_response=True)
            today = (resp or {}).get(entity, {}).get("forecast", [{}])[0]
            high, low = today.get("temperature"), today.get("templow")
        except (HomeAssistantError, IndexError, AttributeError) as err:
            _LOGGER.debug("No daily forecast from %s: %s", entity, err)
        a = st.attributes
        self._condition = st.state
        self.publish(fmt.weather(
            self.data.get("title") or self.hass.config.location_name, st.state, a.get("temperature"), high, low,
            a.get("wind_speed"), a.get("wind_speed_unit") or ""))


def _is_tv_input(state: State) -> bool:
    # A Sonos soundbar passing TV audio reports "playing" with the title "TV"; that is not a song.
    return str(state.attributes.get("media_content_id") or "").startswith("x-sonos-htastream:")


class NowPlayingSource(Source):
    kind = "now_playing"
    _stop_timer: CALLBACK_TYPE | None = None

    def listen(self) -> None:
        self.on_change(self.data["entity_ids"])
        self._unsubs.append(lambda: self._stop_timer and self._stop_timer())

    async def async_update(self, event: Event[EventStateChangedData] | None = None) -> None:
        players = [self.hass.states.get(e) for e in self.data["entity_ids"]]
        playing = [p for p in players if p and p.state == "playing" and p.attributes.get("media_title")
                   and not _is_tv_input(p)]
        # Prefer the player that just changed, so the board follows whatever was started last.
        if event and (new := event.data["new_state"]) in playing:
            playing.insert(0, new)
        if playing:
            if self._stop_timer:
                self._stop_timer()
                self._stop_timer = None
            a = playing[0].attributes
            return self.publish(fmt.now_playing(a.get("media_title", ""), a.get("media_artist") or ""))
        if self._text and not self._stop_timer:
            self._stop_timer = async_call_later(self.hass, STOPPED_GRACE, self._stopped)

    @callback
    def _stopped(self, _now: datetime) -> None:
        self._stop_timer = None
        self.publish(None)


class CalendarSource(Source):
    kind = "calendar"
    def listen(self) -> None:
        self.on_change([self.data["entity_id"]])
        self.every(timedelta(minutes=5))
        self.at_midnight()

    async def async_update(self, *_: Any) -> None:
        entity = self.data["entity_id"]
        now = dt_util.now()
        agenda = self.data.get("mode") == "agenda"
        end = dt_util.start_of_local_day(now + timedelta(days=1)) if agenda else now + timedelta(days=30)
        start = dt_util.start_of_local_day(now) if agenda else now
        try:
            resp = await self.hass.services.async_call(
                "calendar", "get_events", {"entity_id": entity, "start_date_time": start, "end_date_time": end},
                blocking=True, return_response=True)
        except HomeAssistantError as err:
            _LOGGER.debug("No events from %s: %s", entity, err)
            return self.publish(None)
        events = []
        for ev in (resp or {}).get(entity, {}).get("events", []):
            raw = str(ev["start"])
            # All-day events come as a bare date, which parse_datetime would read as midnight.
            s = dt_util.parse_datetime(raw) if len(raw) > 10 else None
            events.append((ev.get("summary") or "", dt_util.as_local(s) if s else dt_util.parse_date(raw[:10])))
        events.sort(key=lambda e: (e[1] if isinstance(e[1], datetime)
                                   else dt_util.start_of_local_day(e[1])))
        if agenda:
            return self.publish(fmt.agenda(events))
        self.publish(fmt.next_event(*events[0], now.date()) if events else None)


class SportsSource(Source):
    kind = "sports"
    def listen(self) -> None:
        self.on_change([self.data["entity_id"]])

    async def async_update(self, *_: Any) -> None:
        st = self.hass.states.get(self.data["entity_id"])
        self.publish(fmt.sports(dict(st.attributes), st.state) if st else None)


class QuoteSource(Source):
    kind = "quote"
    def listen(self) -> None:
        self.at_midnight()

    async def async_update(self, *_: Any) -> None:
        self.publish(fmt.quote(QUOTES, dt_util.now().date()))


class CountdownSource(Source):
    kind = "countdown"
    def listen(self) -> None:
        self.at_midnight()

    async def async_update(self, *_: Any) -> None:
        target = dt_util.parse_date(self.data["date"]) or date.min
        self.publish(fmt.countdown(self.data["name"], target, dt_util.now().date()))


SOURCES: dict[str, type[Source]] = {
    "weather": WeatherSource,
    "now_playing": NowPlayingSource,
    "calendar": CalendarSource,
    "sports": SportsSource,
    "quote": QuoteSource,
    "countdown": CountdownSource,
}
