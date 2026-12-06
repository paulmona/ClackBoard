from datetime import timedelta

from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "clackboard"
BOARD = "sensor.clackboard_board"


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="ClackBoard", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def add_source(hass, entry, kind, data):
    flow = await hass.config_entries.subentries.async_init((entry.entry_id, kind), context={"source": "user"})
    assert flow["type"] == "form"
    result = await hass.config_entries.subentries.async_configure(flow["flow_id"], data)
    assert result["type"] == "create_entry", result
    await hass.async_block_till_done()
    return next(s for s in entry.subentries.values() if s.subentry_type == kind)


def board(hass):
    return hass.states.get(BOARD)


def fake_service(hass, domain, service, response):
    hass.services.async_register(domain, service, lambda call: response, supports_response=SupportsResponse.ONLY)


async def test_weather(hass: HomeAssistant):
    hass.config.location_name = "Collingwood"
    hass.states.async_set("weather.home", "rainy", {"temperature": 2.4, "wind_speed": 3.2, "wind_speed_unit": "km/h"})
    fake_service(hass, "weather", "get_forecasts", {"weather.home": {"forecast": [{"temperature": 5.1, "templow": 1.6}]}})
    entry = await setup(hass)
    await add_source(hass, entry, "weather", {"entity_id": "weather.home", "priority": "ambient", "weight": 1})
    assert board(hass).attributes["message"] == "COLLINGWOOD\nRAINY\nNOW 2°\nHIGH 5° LOW 2°\nWIND 3 KM/H"
    assert board(hass).state == "Weather: home"
    assert board(hass).attributes["id"].startswith("source_")

    hass.states.async_set("weather.home", "sunny", {"temperature": 8, "wind_speed": 3.2, "wind_speed_unit": "km/h"})
    await hass.async_block_till_done()
    assert board(hass).attributes["message"].startswith("COLLINGWOOD\nSUNNY\nNOW 8°")


async def test_now_playing_and_stop_grace(hass: HomeAssistant, freezer):
    hass.states.async_set("media_player.gym", "idle")
    entry = await setup(hass)
    await add_source(hass, entry, "now_playing", {"entity_ids": ["media_player.gym"], "priority": "ambient", "weight": 1})
    assert board(hass).state == "idle"

    hass.states.async_set("media_player.gym", "playing", {"media_title": "Shoop - Radio Edit", "media_artist": "Salt-N-Pepa"})
    await hass.async_block_till_done()
    assert board(hass).attributes["message"] == "NOW PLAYING\nSHOOP\nSALT-N-PEPA"

    hass.states.async_set("media_player.gym", "paused", {"media_title": "Shoop - Radio Edit"})
    await hass.async_block_till_done()
    assert board(hass).attributes["message"] == "NOW PLAYING\nSHOOP\nSALT-N-PEPA"
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert board(hass).state == "idle"


async def test_now_playing_ignores_sonos_tv_input(hass: HomeAssistant, freezer):
    hass.states.async_set("media_player.arc", "idle")
    entry = await setup(hass)
    await add_source(hass, entry, "now_playing", {"entity_ids": ["media_player.arc"], "priority": "ambient", "weight": 1})

    tv = {"media_title": "TV", "media_content_id": "x-sonos-htastream:RINCON_38420BE2FBA701400:spdif"}
    hass.states.async_set("media_player.arc", "playing", tv)
    await hass.async_block_till_done()
    assert board(hass).state == "idle"

    hass.states.async_set("media_player.arc", "playing", {"media_title": "Shoop", "media_artist": "Salt-N-Pepa"})
    await hass.async_block_till_done()
    assert board(hass).attributes["message"] == "NOW PLAYING\nSHOOP\nSALT-N-PEPA"

    hass.states.async_set("media_player.arc", "playing", tv)
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert board(hass).state == "idle"


async def test_source_clears_item_restored_after_restart(hass: HomeAssistant, freezer):
    hass.states.async_set("media_player.arc", "playing", {"media_title": "Shoop", "media_artist": "Salt-N-Pepa"})
    entry = await setup(hass)
    await add_source(hass, entry, "now_playing", {"entity_ids": ["media_player.arc"], "priority": "ambient", "weight": 1})
    assert board(hass).attributes["message"] == "NOW PLAYING\nSHOOP\nSALT-N-PEPA"
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set("media_player.arc", "idle")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert board(hass).state == "idle"
    assert board(hass).attributes["queue"] == []
async def test_hide_while_entity_is_on(hass: HomeAssistant):
    hass.states.async_set("input_boolean.guest_mode", "off")
    entry = await setup(hass)
    await add_source(hass, entry, "countdown", {"name": "Trip", "date": "2099-01-01", "priority": "ambient",
                                                "weight": 1, "hide_when": "input_boolean.guest_mode"})
    assert board(hass).state == "Countdown: Trip"

    hass.states.async_set("input_boolean.guest_mode", "on")
    await hass.async_block_till_done()
    assert board(hass).state == "idle"

    hass.states.async_set("input_boolean.guest_mode", "off")
    await hass.async_block_till_done()
    assert board(hass).state == "Countdown: Trip"


async def test_emoji_follows_the_weather(hass: HomeAssistant):
    hass.config.location_name = "Collingwood"
    hass.states.async_set("weather.home", "sunny", {"temperature": 8})
    fake_service(hass, "weather", "get_forecasts", {"weather.home": {"forecast": []}})
    entry = await setup(hass)
    await add_source(hass, entry, "weather", {"entity_id": "weather.home", "priority": "ambient", "weight": 1,
                                              "emoji": True})
    assert board(hass).attributes["message"].startswith("COLLINGWOOD\n☀️ SUNNY\n")

    hass.states.async_set("weather.home", "cloudy", {"temperature": 8})
    await hass.async_block_till_done()
    assert board(hass).attributes["message"].startswith("COLLINGWOOD\n☁️ CLOUDY\n")


async def test_emoji_custom_and_off(hass: HomeAssistant):
    hass.states.async_set("media_player.arc", "playing", {"media_title": "Shoop", "media_artist": "Salt-N-Pepa"})
    entry = await setup(hass)
    sub = await add_source(hass, entry, "now_playing", {"entity_ids": ["media_player.arc"], "priority": "ambient",
                                                        "weight": 1, "emoji": True, "emoji_char": "🎸"})
    assert board(hass).attributes["message"] == "🎸 NOW PLAYING\nSHOOP\nSALT-N-PEPA"

    hass.config_entries.async_update_subentry(entry, sub, data={**sub.data, "emoji": False})
    await hass.async_block_till_done()
    assert board(hass).attributes["message"] == "NOW PLAYING\nSHOOP\nSALT-N-PEPA"


async def test_calendar_next_event(hass: HomeAssistant):
    start = (dt_util.now() + timedelta(hours=2)).replace(minute=30, second=0, microsecond=0)
    fake_service(hass, "calendar", "get_events",
                 {"calendar.home": {"events": [{"summary": "Dentist", "start": start.isoformat(), "end": start.isoformat()}]}})
    hass.states.async_set("calendar.home", "off")
    entry = await setup(hass)
    await add_source(hass, entry, "calendar", {"entity_id": "calendar.home", "mode": "next", "priority": "ambient", "weight": 1})
    assert board(hass).attributes["message"].startswith("NEXT UP\nDENTIST\n")


async def test_calendar_all_day_agenda(hass: HomeAssistant):
    today = dt_util.now().date().isoformat()
    fake_service(hass, "calendar", "get_events",
                 {"calendar.home": {"events": [{"summary": "Garbage day", "start": today, "end": today}]}})
    hass.states.async_set("calendar.home", "off")
    entry = await setup(hass)
    await add_source(hass, entry, "calendar", {"entity_id": "calendar.home", "mode": "agenda", "priority": "ambient", "weight": 1})
    assert board(hass).attributes["message"] == "TODAY\nGARBAGE DAY"


async def test_sports(hass: HomeAssistant):
    hass.states.async_set("sensor.leafs", "IN", {"team_abbr": "TOR", "opponent_abbr": "BOS", "team_score": 3,
                                                  "opponent_score": 2, "clock": "3rd 12:45"})
    entry = await setup(hass)
    await add_source(hass, entry, "sports", {"entity_id": "sensor.leafs", "priority": "ambient", "weight": 1})
    assert board(hass).attributes["message"] == "TOR 3\nBOS 2\n3RD 12:45"
    hass.states.async_set("sensor.leafs", "NOT_FOUND", {})
    await hass.async_block_till_done()
    assert board(hass).state == "idle"


async def test_quote_and_countdown_rotate_with_weight(hass: HomeAssistant, freezer):
    entry = await setup(hass)
    target = (dt_util.now().date() + timedelta(days=24)).isoformat()
    await add_source(hass, entry, "countdown", {"name": "Christmas", "date": target, "priority": "ambient", "weight": 2})
    await add_source(hass, entry, "quote", {"priority": "ambient", "weight": 1})
    seen = set()
    for _ in range(4):
        seen.add(board(hass).attributes["message"].split("\n")[0])
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert "CHRISTMAS" in seen and len(seen) == 2


async def test_schedule_window(hass: HomeAssistant):
    entry = await setup(hass)
    now = dt_util.now()
    start, end = (now + timedelta(hours=1)).strftime("%H:%M:00"), (now + timedelta(hours=2)).strftime("%H:%M:00")
    await add_source(hass, entry, "quote", {"priority": "ambient", "weight": 1, "active_from": start, "active_to": end})
    assert board(hass).state == "idle"


async def test_reconfigure_and_remove(hass: HomeAssistant):
    entry = await setup(hass)
    sub = await add_source(hass, entry, "countdown", {"name": "Christmas", "date": "2099-12-25", "priority": "ambient", "weight": 1})
    flow = await entry.start_subentry_reconfigure_flow(hass, sub.subentry_id)
    result = await hass.config_entries.subentries.async_configure(
        flow["flow_id"], {"name": "New Year", "date": "2099-12-31", "priority": "ambient", "weight": 1})
    assert result["type"] == "abort" and result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert board(hass).attributes["message"].startswith("NEW YEAR")
    assert hass.config_entries.async_remove_subentry(entry, sub.subentry_id)
    await hass.async_block_till_done()
    assert board(hass).state == "idle"


async def test_removed_source_item_does_not_come_back(hass: HomeAssistant, hass_storage):
    # Removing a source reloads the board, and the reload could read storage before the clear was saved.
    entry = MockConfigEntry(domain=DOMAIN, title="ClackBoard", data={})
    entry.add_to_hass(hass)
    gone = {"id": "source_removed", "message": "CURRENT WEATHER", "priority": "ambient", "duration": None,
            "posted": 0.0, "weight": 1.0, "name": "Weather: gone"}
    posted = {**gone, "id": "news", "message": "HELLO", "name": None}
    hass_storage[f"{DOMAIN}.{entry.entry_id}"] = {
        "version": 1, "key": f"{DOMAIN}.{entry.entry_id}", "data": {"queue": {"items": [gone, posted]}}}
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert [i["id"] for i in board(hass).attributes["queue"]] == ["news"]
