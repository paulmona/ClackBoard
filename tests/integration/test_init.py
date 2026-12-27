import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "clackboard"
BOARD = "sensor.clackboard_board"


async def setup(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, title="ClackBoard", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def post(hass, **data):
    await hass.services.async_call(DOMAIN, "post", data, blocking=True)


async def test_config_flow(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert hass.states.get(BOARD).state == "idle"
    assert hass.states.get("switch.clackboard_rotation").state == "on"
    assert hass.states.get("number.clackboard_rotation_cadence").state == "60.0"


async def test_queue_through_services(hass: HomeAssistant, freezer):
    await setup(hass)
    await post(hass, message="SUNNY 20°", priority="ambient", id="weather")
    st = hass.states.get(BOARD)
    assert st.state == "weather"
    assert st.attributes["message"] == "SUNNY 20°"

    await post(hass, message="SOMEONE AT THE DOOR", priority="alert", id="door", duration={"seconds": 30})
    assert hass.states.get(BOARD).state == "door"

    freezer.tick(timedelta(seconds=31))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(BOARD).state == "weather"

    await post(hass, message="RAIN 12°", priority="ambient", id="weather")
    assert hass.states.get(BOARD).attributes["message"] == "RAIN 12°"

    await hass.services.async_call(DOMAIN, "clear", {"id": "weather"}, blocking=True)
    assert hass.states.get(BOARD).state == "idle"


async def test_full_grid_and_transition(hass: HomeAssistant):
    await setup(hass)
    grid = [[63] * 22 for _ in range(6)]
    await post(hass, message=grid, transition="wave")
    msg = json.loads(hass.states.get(BOARD).attributes["message"])
    assert msg == {"characters": grid, "transition": "wave"}
    assert len(hass.states.get(BOARD).attributes["message"]) > 255


async def test_entrance(hass: HomeAssistant):
    await setup(hass)
    await post(hass, message="GOOD MORNING", entrance="instant")
    assert json.loads(hass.states.get(BOARD).attributes["message"]) == {"text": "GOOD MORNING", "entrance": "instant"}
    await hass.services.async_call(DOMAIN, "clear", {}, blocking=True)
    await post(hass, message="HELLO")
    assert hass.states.get(BOARD).attributes["message"] == "HELLO"  # no entrance, plain text as before


async def test_emoji(hass: HomeAssistant):
    await setup(hass)
    await post(hass, message="PACKAGE 📦")
    assert hass.states.get(BOARD).attributes["message"] == "PACKAGE 📦"  # plain text passes straight through
    await hass.services.async_call(DOMAIN, "clear", {}, blocking=True)
    await post(hass, message="GO 🇨🇦", emoji="colour")
    assert hass.states.get(BOARD).attributes["message"] == '{"text":"GO 🇨🇦","emoji":"colour"}'
    await hass.services.async_call(DOMAIN, "clear", {}, blocking=True)
    await post(hass, message="GO 🇺🇸", emoji="color")  # US spelling, sent to the TV as colour
    assert hass.states.get(BOARD).attributes["message"] == '{"text":"GO 🇺🇸","emoji":"colour"}'
    await hass.services.async_call(DOMAIN, "clear", {}, blocking=True)
    await post(hass, message=[["🎃", "A"], [0, "👻"]], priority="alert")
    attrs = hass.states.get(BOARD).attributes
    assert json.loads(attrs["message"]) == {"characters": [["🎃", "A"], [0, "👻"]]}
    assert (attrs["rows"], attrs["cols"]) == (2, 2)


async def test_rotation_entities(hass: HomeAssistant, freezer):
    await setup(hass)
    await post(hass, message="A", priority="ambient", id="a")
    await post(hass, message="B", priority="ambient", id="b")
    await hass.services.async_call("number", "set_value",
                                   {"entity_id": "number.clackboard_rotation_cadence", "value": 20}, blocking=True)
    assert hass.states.get(BOARD).state == "a"
    freezer.tick(timedelta(seconds=21))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(BOARD).state == "b"
    await hass.services.async_call("switch", "turn_off",
                                   {"entity_id": "switch.clackboard_rotation"}, blocking=True)
    freezer.tick(timedelta(seconds=60))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(BOARD).state == "b"


async def test_timer(hass: HomeAssistant):
    await setup(hass)
    await hass.services.async_call(DOMAIN, "timer_start", {"duration": {"minutes": 5}}, blocking=True)
    t = hass.states.get(BOARD).attributes["timer"]
    assert t["paused"] is None and t["ends_at"] > 0
    await hass.services.async_call(DOMAIN, "timer_pause", {}, blocking=True)
    assert hass.states.get(BOARD).attributes["timer"]["paused"] in (299, 300)
    await hass.services.async_call(DOMAIN, "timer_resume", {}, blocking=True)
    assert hass.states.get(BOARD).attributes["timer"]["paused"] is None
    await hass.services.async_call(DOMAIN, "timer_cancel", {}, blocking=True)
    assert hass.states.get(BOARD).attributes["timer"] is None


async def test_timer_and_content_take_turns(hass: HomeAssistant, freezer):
    await setup(hass)
    await hass.services.async_call("number", "set_value", {"entity_id": "number.clackboard_rotation_cadence", "value": 10},
                                   blocking=True)
    await post(hass, message="A", priority="ambient", id="a")
    await post(hass, message="B", priority="ambient", id="b")
    await hass.services.async_call(DOMAIN, "timer_start", {"duration": {"minutes": 5}}, blocking=True)
    seen = []
    for _ in range(6):
        st = hass.states.get(BOARD)
        seen.append("timer" if st.attributes["timer_up"] else st.state)
        freezer.tick(timedelta(seconds=10.1))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert seen[0::2] == ["timer"] * 3
    assert set(seen[1::2]) == {"a", "b"}  # the timer's turns don't hide the same item every time
    await hass.services.async_call(DOMAIN, "timer_cancel", {}, blocking=True)
    assert hass.states.get(BOARD).attributes["timer_up"] is False


async def test_unload(hass: HomeAssistant):
    entry = await setup(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_queue_survives_reload(hass: HomeAssistant, freezer):
    entry = await setup(hass)
    await post(hass, message="SUNNY", priority="ambient", id="weather")
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(BOARD).state == "weather"
    assert hass.states.get(BOARD).attributes["message"] == "SUNNY"


async def test_board_size_stays_until_changed(hass: HomeAssistant, freezer):
    entry = await setup(hass)
    attrs = lambda: hass.states.get(BOARD).attributes
    assert (attrs()["rows"], attrs()["cols"]) == (6, 22)
    await post(hass, message="BIG", rows=12, cols=40, priority="alert", id="msg")
    assert (attrs()["rows"], attrs()["cols"]) == (12, 40)
    await post(hass, message="NO SIZE", priority="alert", id="msg")  # keeps the current size
    assert (attrs()["rows"], attrs()["cols"]) == (12, 40)
    await post(hass, message="SAME", rows=12, cols=40, priority="alert", id="msg")  # same size, nothing changes
    await post(hass, message="WIDER", cols=50, priority="alert", id="msg")  # one side only
    assert (attrs()["rows"], attrs()["cols"]) == (12, 50)
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert (attrs()["rows"], attrs()["cols"]) == (12, 50)


async def test_grid_carries_its_size(hass: HomeAssistant):
    await setup(hass)
    attrs = lambda: hass.states.get(BOARD).attributes
    await post(hass, message=[[1] * 30 for _ in range(10)], priority="alert")
    assert (attrs()["rows"], attrs()["cols"]) == (10, 30)
    await post(hass, message={"characters": [[2] * 8 for _ in range(3)]}, priority="alert")
    assert (attrs()["rows"], attrs()["cols"]) == (3, 8)


async def test_size_waits_for_its_item(hass: HomeAssistant, freezer):
    await setup(hass)
    attrs = lambda: hass.states.get(BOARD).attributes
    await post(hass, message="DOOR", priority="alert", id="door")
    await post(hass, message=[[1] * 40 for _ in range(12)], priority="normal", id="trains")
    assert hass.states.get(BOARD).state == "door"
    assert (attrs()["rows"], attrs()["cols"]) == (6, 22)  # queued behind the alert, so no resize yet
    await hass.services.async_call(DOMAIN, "clear", {"id": "door"}, blocking=True)
    assert hass.states.get(BOARD).state == "trains"
    assert (attrs()["rows"], attrs()["cols"]) == (12, 40)


async def test_ambient_rotation_carries_sizes(hass: HomeAssistant, freezer):
    await setup(hass)
    attrs = lambda: hass.states.get(BOARD).attributes
    await post(hass, message="SMALL", priority="ambient", id="a", rows=6, cols=22)
    await post(hass, message="BIG", priority="ambient", id="b", rows=12, cols=40)
    seen = set()
    for _ in range(4):
        seen.add((hass.states.get(BOARD).state, attrs()["rows"], attrs()["cols"]))
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert seen == {("a", 6, 22), ("b", 12, 40)}


async def test_board_size_limits(hass: HomeAssistant):
    import pytest
    import voluptuous as vol
    await setup(hass)
    for bad in ({"rows": 0}, {"rows": 25}, {"cols": 65}):
        with pytest.raises(vol.Invalid):
            await post(hass, message="X", **bad)


async def test_serves_the_dashboard_card(hass: HomeAssistant):
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    hass.config.components.add("frontend")
    with patch("homeassistant.components.frontend.add_extra_js_url") as add_js:
        await setup(hass)
    (paths,), _ = hass.http.async_register_static_paths.call_args
    assert paths[0].url_path == "/clackboard/clackboard-card.js"
    assert Path(paths[0].path).is_file()
    url = add_js.call_args.args[1]
    assert url.startswith("/clackboard/clackboard-card.js?v=")


async def test_composer_favourites_and_history(hass: HomeAssistant, hass_ws_client, hass_storage, freezer):
    await setup(hass)
    ws = await hass_ws_client(hass)

    async def cmd(type_, **data):
        await ws.send_json_auto_id({"type": f"clackboard/composer{type_}", **data})
        res = await ws.receive_json()
        assert res["success"], res
        return res["result"]

    assert await cmd("") == {"favourites": [], "history": []}
    for m in ("ONE", "TWO", "ONE"):
        result = await cmd("/sent", message=m)
    assert result["history"] == ["ONE", "TWO"]
    await cmd("/favourite", message="HI")
    await cmd("/favourite", message="BYE")
    assert (await cmd("/favourite", message="HI", keep=False))["favourites"] == ["BYE"]

    for _ in range(25):
        result = await cmd("/sent", message=f"M{_}")
    assert len(result["history"]) == 20 and result["history"][0] == "M24"

    freezer.tick(timedelta(seconds=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass_storage["clackboard.composer"]["data"]["favourites"] == ["BYE"]
