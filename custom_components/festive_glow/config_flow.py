"""Config flow and settings for Festive Glow."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)

from . import engine
from .const import (
    CONF_ALARM_MINUTES,
    CONF_ALARM_PANELS,
    CONF_BED_TIME,
    CONF_BRIGHTNESS,
    CONF_EFFECT,
    CONF_LIGHTS,
    CONF_OFF_AT_SUNRISE,
    CONF_PEOPLE,
    CONF_SEASON_ENABLED,
    CONF_SEASON_END,
    CONF_SEASON_START,
    CONF_START_MODE,
    CONF_START_TIME,
    CONF_SUN_OFFSET,
    CONF_WAKE_ALARMS,
    CONF_WIND_DOWN,
    CONF_WIND_DOWN_BRIGHTNESS,
    DEFAULTS,
    DOMAIN,
    LIGHT_DOMAINS,
    option,
    season_from_options,
)

LIGHTS = EntitySelector(EntitySelectorConfig(domain=LIGHT_DOMAINS, multiple=True))
PERCENT = NumberSelector(
    NumberSelectorConfig(
        min=1, max=100, step=1, mode=NumberSelectorMode.SLIDER, unit_of_measurement="%"
    )
)
START_MODE = SelectSelector(
    SelectSelectorConfig(
        options=engine.START_MODES, translation_key=CONF_START_MODE, mode=SelectSelectorMode.LIST
    )
)


def _minutes(low: int, high: int) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=low, max=high, step=1, mode=NumberSelectorMode.BOX, unit_of_measurement="min"
        )
    )


# Settings screen: section name -> its fields
SECTIONS: dict[str, dict[str, Any]] = {
    "lights": {
        CONF_LIGHTS: LIGHTS,
        CONF_BRIGHTNESS: PERCENT,
        CONF_EFFECT: TextSelector(),
    },
    "turn_on": {
        CONF_START_MODE: START_MODE,
        CONF_START_TIME: TimeSelector(),
        CONF_SUN_OFFSET: _minutes(-180, 180),
        CONF_WAKE_ALARMS: EntitySelector(
            EntitySelectorConfig(domain="sensor", device_class="timestamp", multiple=True)
        ),
    },
    "turn_off": {
        CONF_BED_TIME: TimeSelector(),
        CONF_PEOPLE: EntitySelector(
            EntitySelectorConfig(domain=["person", "device_tracker"], multiple=True)
        ),
        CONF_OFF_AT_SUNRISE: BooleanSelector(),
        CONF_WIND_DOWN: _minutes(0, 180),
        CONF_WIND_DOWN_BRIGHTNESS: PERCENT,
    },
    "alarm": {
        CONF_ALARM_PANELS: EntitySelector(
            EntitySelectorConfig(domain="alarm_control_panel", multiple=True)
        ),
        CONF_ALARM_MINUTES: _minutes(0, 240),
    },
    "season": {
        CONF_SEASON_ENABLED: BooleanSelector(),
        CONF_SEASON_START: TextSelector(),
        CONF_SEASON_END: TextSelector(),
    },
}

# Fields that may be left empty
OPTIONAL = {CONF_EFFECT}
NUMBERS = {
    CONF_BRIGHTNESS,
    CONF_SUN_OFFSET,
    CONF_WIND_DOWN,
    CONF_WIND_DOWN_BRIGHTNESS,
    CONF_ALARM_MINUTES,
}


def default_options(lights: list[str] | None = None, start_mode: str | None = None) -> dict[str, Any]:
    options = dict(DEFAULTS)
    options[CONF_LIGHTS] = list(lights or [])
    if start_mode in engine.START_MODES:
        options[CONF_START_MODE] = start_mode
    return options


class FestiveGlowConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a group of lights."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title=user_input["name"],
                data={},
                options=default_options(user_input[CONF_LIGHTS], user_input[CONF_START_MODE]),
            )
        schema = vol.Schema(
            {
                vol.Required("name"): TextSelector(),
                vol.Required(CONF_LIGHTS): LIGHTS,
                vol.Required(CONF_START_MODE, default=engine.START_TIME): START_MODE,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return FestiveGlowOptionsFlow()


class FestiveGlowOptionsFlow(OptionsFlow):
    """All of a group's settings on one screen, in sections."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        options = dict(self.config_entry.options)
        errors: dict[str, str] = {}
        placeholders = {"problem": ""}
        if user_input is not None:
            for name, fields in SECTIONS.items():
                given = user_input.get(name, {})
                for key in fields:
                    if key in given:
                        value = given[key]
                        options[key] = int(value) if key in NUMBERS else value
                    elif key in OPTIONAL:
                        options.pop(key, None)
            try:
                season_from_options(options)
            except ValueError as err:
                errors["base"] = "bad_season"
                placeholders["problem"] = str(err)
            else:
                return self.async_create_entry(data=options)

        schema: dict[Any, Any] = {}
        for name, fields in SECTIONS.items():
            inner: dict[Any, Any] = {}
            for key, selector in fields.items():
                if key in OPTIONAL:
                    current = options.get(key)
                    marker = vol.Optional(
                        key, description={"suggested_value": current} if current else None
                    )
                else:
                    marker = vol.Required(key, default=option(options, key))
                inner[marker] = selector
            collapsed = name not in ("lights", "turn_on", "turn_off") and not (
                errors and name == "season"
            )
            schema[vol.Optional(name)] = section(vol.Schema(inner), {"collapsed": collapsed})
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(schema),
            errors=errors,
            description_placeholders=placeholders,
        )
