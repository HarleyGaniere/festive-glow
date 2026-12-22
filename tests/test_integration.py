"""Integration tests using a real Home Assistant core with mocked entities."""

from __future__ import annotations

from datetime import timedelta

import pytest
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.festive_glow.config_flow import default_options
from custom_components.festive_glow.const import (
    CONF_ALARM_MINUTES,
    CONF_ALARM_PANELS,
    CONF_BRIGHTNESS,
    CONF_LIGHTS,
    CONF_PEOPLE,
    CONF_SEASON_ENABLED,
    CONF_SEASON_END,
    CONF_SEASON_START,
    CONF_START_MODE,
    CONF_WAKE_ALARMS,
    DOMAIN,
)

TREE = "switch.living_room_outlet"
SNOWMAN = "light.snowman"
PERSON = "person.harley"
PANEL = "alarm_control_panel.home"
PHONE = "sensor.phone_next_alarm"


@pytest.fixture(autouse=True)
async def eastern(hass: HomeAssistant):
    await hass.config.async_set_time_zone("America/New_York")


def set_tree(hass, state="off", context=None):
    hass.states.async_set(TREE, state, {"friendly_name": "Tree"}, context=context)


def set_snowman(hass, state="off", brightness=None, context=None):
    attrs = {"supported_color_modes": ["brightness"], "friendly_name": "Snowman"}
    if brightness is not None:
        attrs["brightness"] = brightness
    hass.states.async_set(SNOWMAN, state, attrs, context=context)


async def setup(hass: HomeAssistant, freezer, when="2026-12-22 12:00:00", lights=(TREE,), **options):
    freezer.move_to(dt_util.parse_datetime(f"{when}-05:00"))
    set_tree(hass)
    set_snowman(hass)
    # Load the real switch component first so its services don't replace the mocks
    assert await async_setup_component(hass, "switch", {})
    calls = {
        f"{domain}.{name}": async_mock_service(hass, domain, name)
        for domain in ("switch", "light")
        for name in ("turn_on", "turn_off")
    }
    opts = default_options(list(lights))
    opts.update(options)
    entry = MockConfigEntry(domain=DOMAIN, title="Indoor Christmas Lights", data={}, options=opts)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, calls


async def tick(hass, freezer, minutes=1):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def status(hass):
    return hass.states.get("sensor.indoor_christmas_lights_status").state


async def test_setup_turns_on_during_the_day(hass: HomeAssistant, freezer):
    _, calls = await setup(hass, freezer)
    assert calls["switch.turn_on"][-1].data == {"entity_id": TREE}
    assert status(hass) == "On since 07:00 until 22:00"
    assert hass.states.get("switch.indoor_christmas_lights_automatic_control").state == "on"


async def test_bedtime_turns_off(hass: HomeAssistant, freezer):
    _, calls = await setup(hass, freezer, when="2026-12-22 21:59:00")
    set_tree(hass, "on", context=Context(id=calls["switch.turn_on"][-1].context.id))
    await tick(hass, freezer, minutes=1)
    assert calls["switch.turn_off"][-1].data == {"entity_id": TREE}
    assert status(hass) == "Off for bedtime until 07:00"


async def test_off_at_night_does_nothing(hass: HomeAssistant, freezer):
    _, calls = await setup(hass, freezer, when="2026-12-22 23:00:00")
    assert not calls["switch.turn_on"] and not calls["switch.turn_off"]


async def test_manual_change_is_left_alone(hass: HomeAssistant, freezer):
    _, calls = await setup(hass, freezer)
    set_tree(hass, "on", context=Context(id=calls["switch.turn_on"][-1].context.id))
    await tick(hass, freezer)
    set_tree(hass, "off")  # someone pulled the switch
    await hass.async_block_till_done()
    assert status(hass) == "Left alone after a manual change until 22:00"
    turned_on = len(calls["switch.turn_on"])
    await tick(hass, freezer, minutes=5)
    assert len(calls["switch.turn_on"]) == turned_on


async def test_buttons(hass: HomeAssistant, freezer):
    _, calls = await setup(hass, freezer)
    set_tree(hass, "on", context=Context(id=calls["switch.turn_on"][-1].context.id))
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.indoor_christmas_lights_turn_off"}, blocking=True
    )
    await hass.async_block_till_done()
    assert calls["switch.turn_off"][-1].data == {"entity_id": TREE}
    assert status(hass) == "Turned off until 22:00"
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.indoor_christmas_lights_back_to_schedule"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert status(hass) == "On since 07:00 until 22:00"


async def test_nobody_home(hass: HomeAssistant, freezer):
    hass.states.async_set(PERSON, "home")
    _, calls = await setup(hass, freezer, **{CONF_PEOPLE: [PERSON]})
    set_tree(hass, "on", context=Context(id=calls["switch.turn_on"][-1].context.id))
    hass.states.async_set(PERSON, "not_home")
    await hass.async_block_till_done()
    assert calls["switch.turn_off"][-1].data == {"entity_id": TREE}
    assert status(hass) == "Off because nobody's home"


async def test_security_alarm(hass: HomeAssistant, freezer):
    hass.states.async_set(PANEL, "armed_night")
    _, calls = await setup(
        hass, freezer, when="2026-12-22 23:00:00", **{CONF_ALARM_PANELS: [PANEL], CONF_ALARM_MINUTES: 10}
    )
    hass.states.async_set(PANEL, "triggered")
    await hass.async_block_till_done()
    assert calls["switch.turn_on"][-1].data == {"entity_id": TREE}
    set_tree(hass, "on", context=Context(id=calls["switch.turn_on"][-1].context.id))
    hass.states.async_set(PANEL, "disarmed")
    await tick(hass, freezer, minutes=1)
    assert not calls["switch.turn_off"]  # stays on a while after
    await tick(hass, freezer, minutes=11)
    assert calls["switch.turn_off"][-1].data == {"entity_id": TREE}


async def test_wake_alarm(hass: HomeAssistant, freezer):
    hass.states.async_set(PHONE, "2026-12-22T11:00:00+00:00", {"device_class": "timestamp"})
    _, calls = await setup(hass, freezer, when="2026-12-22 05:58:00", **{CONF_WAKE_ALARMS: [PHONE]})
    assert not calls["switch.turn_on"]
    await tick(hass, freezer, minutes=2)  # 06:00 Eastern
    assert calls["switch.turn_on"][-1].data == {"entity_id": TREE}
    assert status(hass) == "On since the alarm at 06:00 until 22:00"


async def test_smart_light_brightness(hass: HomeAssistant, freezer):
    _, calls = await setup(hass, freezer, lights=(TREE, SNOWMAN), **{CONF_BRIGHTNESS: 50})
    assert calls["light.turn_on"][-1].data == {"entity_id": SNOWMAN, "brightness_pct": 50}
    assert calls["switch.turn_on"][-1].data == {"entity_id": TREE}


async def test_matching_brightness_is_left(hass: HomeAssistant, freezer):
    set_snowman(hass, "on", 128)
    _, calls = await setup(hass, freezer, lights=(SNOWMAN,), **{CONF_BRIGHTNESS: 50})
    set_snowman(hass, "on", 128)
    await tick(hass, freezer)
    assert len(calls["light.turn_on"]) <= 1


async def test_disabled_leaves_lights_alone(hass: HomeAssistant, freezer):
    entry, _ = await setup(hass, freezer)
    await entry.runtime_data.async_set_enabled(False)
    await hass.async_block_till_done()
    assert status(hass) == "Automatic control is off"
    assert hass.states.get("switch.indoor_christmas_lights_automatic_control").state == "off"


async def test_out_of_season(hass: HomeAssistant, freezer):
    _, calls = await setup(
        hass,
        freezer,
        when="2026-03-01 12:00:00",
        **{CONF_SEASON_ENABLED: True, CONF_SEASON_START: "11-15", CONF_SEASON_END: "01-15"},
    )
    assert not calls["switch.turn_on"]
    assert status(hass) == "Out of season"


async def test_config_flow(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"name": "Outdoor Christmas Lights", CONF_LIGHTS: [TREE], CONF_START_MODE: "sunset"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Outdoor Christmas Lights"
    assert result["options"][CONF_LIGHTS] == [TREE]
    assert result["options"][CONF_START_MODE] == "sunset"


async def test_options_flow(hass: HomeAssistant, freezer):
    entry, _ = await setup(hass, freezer)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "lights": {CONF_LIGHTS: [TREE, SNOWMAN], CONF_BRIGHTNESS: 60},
            "turn_on": {CONF_START_MODE: "time", "start_time": "16:00:00", "sun_offset": 0},
            "turn_off": {"bed_time": "23:00:00", "wind_down": 15, "wind_down_brightness": 20},
            "season": {CONF_SEASON_ENABLED: True, CONF_SEASON_START: "12-01", CONF_SEASON_END: "1-6"},
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_LIGHTS] == [TREE, SNOWMAN]
    assert entry.options[CONF_BRIGHTNESS] == 60
    assert entry.options["bed_time"] == "23:00:00"


async def test_options_reject_bad_season(hass: HomeAssistant, freezer):
    entry, _ = await setup(hass, freezer)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"season": {CONF_SEASON_ENABLED: True, CONF_SEASON_START: "13-40", CONF_SEASON_END: "01-06"}},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "bad_season"}


async def test_hold_ends_at_the_next_change(hass: HomeAssistant, freezer):
    _, calls = await setup(hass, freezer, when="2026-12-22 21:00:00")
    set_tree(hass, "on", context=Context(id=calls["switch.turn_on"][-1].context.id))
    await tick(hass, freezer)
    set_tree(hass, "off")  # someone turned it off early
    await hass.async_block_till_done()
    assert "Left alone" in status(hass)
    await tick(hass, freezer, minutes=60)
    assert status(hass) == "Off for bedtime until 07:00"
    await tick(hass, freezer, minutes=9 * 60)  # 07:00 the next morning
    assert status(hass) == "On since 07:00 until 22:00"
    assert len(calls["switch.turn_on"]) == 2


async def test_sunset_start(hass: HomeAssistant, freezer):
    # The test location is San Diego, where sunset is about 19:47 Eastern
    _, calls = await setup(hass, freezer, when="2026-12-22 19:30:00", **{CONF_START_MODE: "sunset"})
    assert not calls["switch.turn_on"]
    assert status(hass).startswith("Off for bedtime until 19:4")
    await tick(hass, freezer, minutes=30)
    assert calls["switch.turn_on"]
    assert status(hass) == "On since sunset until 22:00"
