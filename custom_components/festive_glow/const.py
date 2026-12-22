"""Names, defaults and option helpers for Festive Glow."""

from __future__ import annotations

from typing import Any

from homeassistant.const import Platform

from . import engine

DOMAIN = "festive_glow"
PLATFORMS = [Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]

# Entities that can be the lights
LIGHT_DOMAINS = ["light", "switch", "input_boolean"]

CONF_LIGHTS = "lights"
CONF_BRIGHTNESS = "brightness"
CONF_EFFECT = "effect"
CONF_START_MODE = "start_mode"
CONF_START_TIME = "start_time"
CONF_SUN_OFFSET = "sun_offset"
CONF_WAKE_ALARMS = "wake_alarms"
CONF_BED_TIME = "bed_time"
CONF_PEOPLE = "people"
CONF_OFF_AT_SUNRISE = "off_at_sunrise"
CONF_WIND_DOWN = "wind_down"
CONF_WIND_DOWN_BRIGHTNESS = "wind_down_brightness"
CONF_ALARM_PANELS = "alarm_panels"
CONF_ALARM_MINUTES = "alarm_minutes"
CONF_SEASON_ENABLED = "season_enabled"
CONF_SEASON_START = "season_start"
CONF_SEASON_END = "season_end"

DEFAULTS: dict[str, Any] = {
    CONF_LIGHTS: [],
    CONF_BRIGHTNESS: 100,
    CONF_START_MODE: engine.START_TIME,
    CONF_START_TIME: "07:00:00",
    CONF_SUN_OFFSET: 0,
    CONF_WAKE_ALARMS: [],
    CONF_BED_TIME: "22:00:00",
    CONF_PEOPLE: [],
    CONF_OFF_AT_SUNRISE: False,
    CONF_WIND_DOWN: 0,
    CONF_WIND_DOWN_BRIGHTNESS: 30,
    CONF_ALARM_PANELS: [],
    CONF_ALARM_MINUTES: 15,
    CONF_SEASON_ENABLED: False,
    CONF_SEASON_START: "11-15",
    CONF_SEASON_END: "01-15",
}


def option(options: dict[str, Any], key: str) -> Any:
    return options.get(key, DEFAULTS.get(key))


def season_from_options(options: dict[str, Any]) -> tuple[tuple[int, int], tuple[int, int]] | None:
    """The season's (month, day) start and end, or None when it isn't used. Raises ValueError."""
    if not option(options, CONF_SEASON_ENABLED):
        return None
    return (
        engine.parse_day(option(options, CONF_SEASON_START)),
        engine.parse_day(option(options, CONF_SEASON_END)),
    )


def settings_from_options(options: dict[str, Any]) -> engine.Settings:
    def clock(key: str):
        try:
            return engine.parse_clock(option(options, key))
        except ValueError:
            return engine.parse_clock(DEFAULTS[key])

    try:
        season = season_from_options(options)
    except ValueError:
        season = None  # the settings screen doesn't save bad dates; be safe anyway

    return engine.Settings(
        start_mode=option(options, CONF_START_MODE),
        start_time=clock(CONF_START_TIME),
        sun_offset=int(option(options, CONF_SUN_OFFSET)),
        bed_time=clock(CONF_BED_TIME),
        off_at_sunrise=bool(option(options, CONF_OFF_AT_SUNRISE)),
        brightness=int(option(options, CONF_BRIGHTNESS)),
        wind_down=int(option(options, CONF_WIND_DOWN)),
        wind_down_brightness=int(option(options, CONF_WIND_DOWN_BRIGHTNESS)),
        season=season,
    )
