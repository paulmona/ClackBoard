"""Favourites and recent messages for the dashboard card, kept in Home Assistant so every device shares them."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN

HISTORY_SIZE = 20
MAX_FAVOURITES = 50
MAX_MESSAGE = 4000


class Composer:
    def __init__(self, hass: HomeAssistant) -> None:
        self._store: Store[dict[str, list[str]]] = Store(hass, 1, f"{DOMAIN}.composer")
        self.favourites: list[str] = []
        self.history: list[str] = []

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.favourites = data.get("favourites", [])
        self.history = data.get("history", [])

    def _save(self) -> None:
        self._store.async_delay_save(lambda: {"favourites": self.favourites, "history": self.history}, 1)

    def as_dict(self) -> dict[str, list[str]]:
        return {"favourites": self.favourites, "history": self.history}

    def sent(self, message: str) -> None:
        self.history = [message, *(m for m in self.history if m != message)][:HISTORY_SIZE]
        self._save()

    def favourite(self, message: str, keep: bool) -> None:
        rest = [m for m in self.favourites if m != message]
        self.favourites = ([*rest, message] if keep else rest)[-MAX_FAVOURITES:]
        self._save()


_MESSAGE = vol.All(str, vol.Length(min=1, max=MAX_MESSAGE))


async def async_setup(hass: HomeAssistant) -> None:
    composer = Composer(hass)
    await composer.async_load()

    @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/composer"})
    @callback
    def get(hass: HomeAssistant, conn: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
        conn.send_result(msg["id"], composer.as_dict())

    @websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/composer/sent", vol.Required("message"): _MESSAGE})
    @callback
    def sent(hass: HomeAssistant, conn: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
        composer.sent(msg["message"])
        conn.send_result(msg["id"], composer.as_dict())

    @websocket_api.websocket_command({
        vol.Required("type"): f"{DOMAIN}/composer/favourite",
        vol.Required("message"): _MESSAGE,
        vol.Optional("keep", default=True): bool,
    })
    @callback
    def favourite(hass: HomeAssistant, conn: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
        composer.favourite(msg["message"], msg["keep"])
        conn.send_result(msg["id"], composer.as_dict())

    for handler in (get, sent, favourite):
        websocket_api.async_register_command(hass, handler)
