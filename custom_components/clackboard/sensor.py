from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import BoardEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    add([BoardSensor(entry, "board")])


class BoardSensor(BoardEntity, SensorEntity):
    """The entity the TV app watches. State names the item showing (a source's title, or the id it was posted
    with). The id and the message are attributes; the message is one so it has no 255-character limit. Kept out
    of history: it changes often and can be large."""

    _unrecorded_attributes = frozenset({"message", "timer", "timer_up", "queue"})

    @property
    def native_value(self) -> str:
        cur = self.board.current
        return (cur.name or cur.id)[:255] if cur else "idle"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        cur = self.board.current
        return {
            "id": cur.id if cur else None,
            "message": cur.message if cur else "",
            "priority": cur.priority if cur else None,
            "timer": self.board.timer,
            "timer_up": self.board.turns.up,
            "rows": self.board.rows,
            "cols": self.board.cols,
            "queue": [{"id": i.id, "name": i.name or i.id, "priority": i.priority} for i in self.board.queue.items],
        }
