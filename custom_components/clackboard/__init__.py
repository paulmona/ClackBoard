"""ClackBoard: a message queue per board (one per TV or room), each exposed as a sensor the TV app watches."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import (
    ATTR_AREA_ID,
    ATTR_DEVICE_ID,
    ATTR_ENTITY_ID,
    ATTR_FLOOR_ID,
    ATTR_LABEL_ID,
    Platform,
)
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_extract_config_entry_ids
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import composer
from .board import Board
from .const import CONF_HOLD, CONF_PRESENCE, DEFAULT_HOLD, DOMAIN, EMOJI_ALIASES, EMOJI_STYLES, ENTRANCES, MAX_COLS, MAX_ROWS, SPEEDS, STYLES
from .queue import NORMAL, PRIORITIES
from .sources import SOURCES

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH, Platform.NUMBER]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
CARD_URL = "/clackboard/clackboard-card.js"

type ClackBoardEntry = ConfigEntry[Board]

_IDS = vol.All(cv.ensure_list, [cv.string])
# An optional target: a board's entity or device, or an area, floor or label holding one. No target means
# every board.
TARGET = {
    vol.Optional(ATTR_ENTITY_ID): cv.comp_entity_ids,
    vol.Optional(ATTR_DEVICE_ID): _IDS,
    vol.Optional(ATTR_AREA_ID): _IDS,
    vol.Optional(ATTR_FLOOR_ID): _IDS,
    vol.Optional(ATTR_LABEL_ID): _IDS,
}
POST_SCHEMA = vol.Schema({
    **TARGET,
    vol.Required("message"): vol.Any(cv.string, list, dict),
    vol.Optional("priority", default=NORMAL): vol.In(PRIORITIES),
    vol.Optional("duration"): cv.time_period,
    vol.Optional("id"): cv.string,
    vol.Optional("transition"): vol.In(STYLES),
    vol.Optional("speed"): vol.In(SPEEDS),
    vol.Optional("entrance"): vol.In(ENTRANCES),
    vol.Optional("emoji"): vol.All(lambda v: EMOJI_ALIASES.get(v, v), vol.In(EMOJI_STYLES)),
    vol.Optional("rows"): vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_ROWS)),
    vol.Optional("cols"): vol.All(vol.Coerce(int), vol.Range(min=1, max=MAX_COLS)),
    vol.Optional("weight", default=1.0): vol.All(vol.Coerce(float), vol.Range(min=0.1, max=10)),
})
CLEAR_SCHEMA = vol.Schema({**TARGET, vol.Optional("id"): cv.string})
TIMER_START_SCHEMA = vol.Schema({**TARGET, vol.Required("duration"): cv.time_period})
TIMER_SCHEMA = vol.Schema(TARGET)


async def _boards(hass: HomeAssistant, call: ServiceCall) -> list[Board]:
    loaded = {e.entry_id: e.runtime_data for e in hass.config_entries.async_entries(DOMAIN)
              if e.state is ConfigEntryState.LOADED}
    if not loaded:
        raise ServiceValidationError("ClackBoard is not set up")
    if not any(k in call.data for k in TARGET):
        return list(loaded.values())
    boards = [loaded[i] for i in await async_extract_config_entry_ids(call) if i in loaded]
    if not boards:
        raise ServiceValidationError("The target has no ClackBoard board")
    return boards


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def post(call: ServiceCall) -> None:
        d = call.data
        for board in await _boards(hass, call):
            board.post(
                d["message"], d["priority"],
                d["duration"].total_seconds() if "duration" in d else None,
                d.get("id"), d.get("transition"), d.get("speed"), d["weight"],
                entrance=d.get("entrance"), emoji=d.get("emoji"), rows=d.get("rows"), cols=d.get("cols"),
            )

    async def clear(call: ServiceCall) -> None:
        for board in await _boards(hass, call):
            board.clear(call.data.get("id"))

    def timer(action: str):
        async def handle(call: ServiceCall) -> None:
            d = call.data.get("duration")
            for board in await _boards(hass, call):
                board.timer_command(action, d.total_seconds() if d else None)
        return handle

    await _register_card(hass)
    await composer.async_setup(hass)
    hass.services.async_register(DOMAIN, "post", post, POST_SCHEMA)
    hass.services.async_register(DOMAIN, "clear", clear, CLEAR_SCHEMA)
    hass.services.async_register(DOMAIN, "timer_start", timer("start"), TIMER_START_SCHEMA)
    for action in ("pause", "resume", "cancel"):
        hass.services.async_register(DOMAIN, f"timer_{action}", timer(action), TIMER_SCHEMA)
    return True


async def _register_card(hass: HomeAssistant) -> None:
    """Serve the dashboard card and load it on every dashboard, so it needs no resource set up by hand."""
    if hass.http is None or "frontend" not in hass.config.components:
        return
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    version = (await async_get_integration(hass, DOMAIN)).version
    await hass.http.async_register_static_paths([
        StaticPathConfig(CARD_URL, str(Path(__file__).parent / "frontend" / "clackboard-card.js"), True)])
    # The version in the URL makes browsers fetch the card again after an update.
    add_extra_js_url(hass, f"{CARD_URL}?v={version}")


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Version 1 allowed one board, with fixed unique IDs and storage key; give them the entry's ID."""
    if entry.version > 2:
        return False
    if entry.version == 1:
        @callback
        def unique_id(e: er.RegistryEntry) -> dict[str, str] | None:
            return None if e.unique_id.startswith(entry.entry_id) else {"new_unique_id": f"{entry.entry_id}_{e.unique_id}"}

        await er.async_migrate_entries(hass, entry.entry_id, unique_id)
        devices = dr.async_get(hass)
        for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
            if (DOMAIN, "board") in device.identifiers:
                devices.async_update_device(device.id, new_identifiers={(DOMAIN, entry.entry_id)})
        old: Store[dict] = Store(hass, 1, DOMAIN)
        if (data := await old.async_load()) is not None:
            await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_save(data)
            await old.async_remove()
        hass.config_entries.async_update_entry(entry, version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ClackBoardEntry) -> bool:
    board = Board(hass, entry.entry_id, entry.options.get(CONF_PRESENCE),
                  entry.options.get(CONF_HOLD, DEFAULT_HOLD))
    await board.async_load()
    entry.runtime_data = board
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Content sources are subentries; adding, changing or removing one, or changing options, reloads the entry.
    board.sources = [SOURCES[s.subentry_type](hass, board, s) for s in entry.subentries.values()
                     if s.subentry_type in SOURCES]
    # A removed source cannot clear its own item. It tries on unload, but the reload can read storage before
    # that save lands, so the item came back and rotated for good. Drop any source item without a source.
    board.drop_orphans({source.item_id for source in board.sources})
    for source in board.sources:
        await source.async_start()
    entry.async_on_unload(entry.add_update_listener(_reload))
    return True


async def _reload(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ClackBoardEntry) -> bool:
    if ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        board = entry.runtime_data
        for source in board.sources:
            source.stop()
        board.shutdown()
    return ok
