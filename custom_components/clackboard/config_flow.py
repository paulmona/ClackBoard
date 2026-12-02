from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

from .const import CONF_HOLD, CONF_PRESENCE, DEFAULT_HOLD, DOMAIN
from .queue import PRIORITIES, AMBIENT


class ClackBoardConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per board. The name becomes the device name, so "Bedroom" gives sensor.bedroom_board."""

    VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            if any(e.title.casefold() == name.casefold() for e in self._async_current_entries()):
                return self.async_abort(reason="already_configured")
            return self.async_create_entry(title=name, data={CONF_NAME: name})
        default = "ClackBoard" if not self._async_current_entries() else ""
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required(CONF_NAME, default=default): sel.TextSelector(),
        }))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BoardOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {kind: type(f"{kind.title()}Flow", (SourceFlow,), {"kind": kind}) for kind in FIELDS}


def _entity(domain: str, multiple: bool = False, integration: str | None = None) -> sel.EntitySelector:
    cfg = sel.EntitySelectorConfig(domain=domain, multiple=multiple)
    if integration:
        cfg = sel.EntitySelectorConfig(domain=domain, multiple=multiple, integration=integration)
    return sel.EntitySelector(cfg)


# Fields per source type: (key, required, selector). Every type also gets the common fields below.
FIELDS: dict[str, list[tuple[str, bool, Any]]] = {
    "weather": [("entity_id", True, _entity("weather")), ("title", False, sel.TextSelector())],
    "now_playing": [("entity_ids", True, _entity("media_player", multiple=True))],
    "calendar": [
        ("entity_id", True, _entity("calendar")),
        ("mode", True, sel.SelectSelector(sel.SelectSelectorConfig(options=["next", "agenda"],
                                                                     translation_key="calendar_mode"))),
    ],
    "sports": [("entity_id", True, _entity("sensor", integration="teamtracker"))],
    "quote": [],
    "countdown": [("name", True, sel.TextSelector()), ("date", True, sel.DateSelector())],
}
COMMON: list[tuple[str, bool, Any]] = [
    ("priority", True, sel.SelectSelector(sel.SelectSelectorConfig(options=list(PRIORITIES),
                                                                   translation_key="priority"))),
    ("weight", True, sel.NumberSelector(sel.NumberSelectorConfig(min=0.5, max=5, step=0.5,
                                                                 mode=sel.NumberSelectorMode.SLIDER))),
    ("active_from", False, sel.TimeSelector()),
    ("active_to", False, sel.TimeSelector()),
    ("hide_when", False, sel.EntitySelector(sel.EntitySelectorConfig())),
    ("emoji", True, sel.BooleanSelector()),
    ("emoji_char", False, sel.TextSelector()),
]
DEFAULTS = {"priority": AMBIENT, "weight": 1, "mode": "next", "emoji": False}


class SourceFlow(ConfigSubentryFlow):
    kind: str

    def _schema(self, current: dict[str, Any]) -> vol.Schema:
        schema = {}
        for key, required, selector in FIELDS[self.kind] + COMMON:
            default = current.get(key, DEFAULTS.get(key))
            marker = vol.Required if required else vol.Optional
            opts = {"default": default} if default is not None else {}
            if not required and key in current:
                opts = {"description": {"suggested_value": current[key]}}
            schema[marker(key, **opts)] = selector
        return vol.Schema(schema)

    def _title(self, data: dict[str, Any]) -> str:
        if self.kind == "countdown":
            return f"Countdown: {data['name']}"
        if self.kind == "quote":
            return "Quote of the day"
        ids = data.get("entity_ids") or [data["entity_id"]]
        names = [(st.name if (st := self.hass.states.get(e)) else e) for e in ids]
        label = {"weather": "Weather", "now_playing": "Now playing", "calendar": "Calendar", "sports": "Sports"}
        return f"{label[self.kind]}: {', '.join(names)}"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        if user_input is not None:
            return self.async_create_entry(title=self._title(user_input), data=user_input)
        return self.async_show_form(step_id="user", data_schema=self._schema({}))

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            return self.async_update_and_abort(self._get_entry(), subentry, title=self._title(user_input),
                                               data=user_input)
        return self.async_show_form(step_id="reconfigure", data_schema=self._schema(dict(subentry.data)))


class BoardOptionsFlow(OptionsFlow):
    """Presence: the board shows content only while one of these sensors sees someone, plus a hold time."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        current = self.config_entry.options
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Optional(CONF_PRESENCE, description={"suggested_value": current.get(CONF_PRESENCE)}):
                sel.EntitySelector(sel.EntitySelectorConfig(domain="binary_sensor", multiple=True)),
            vol.Required(CONF_HOLD, default=current.get(CONF_HOLD, DEFAULT_HOLD)):
                sel.NumberSelector(sel.NumberSelectorConfig(min=0, max=120, step=1,
                                                            unit_of_measurement="min",
                                                            mode=sel.NumberSelectorMode.BOX)),
        }))
