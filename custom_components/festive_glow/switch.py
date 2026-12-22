"""Switch to turn automatic control on and off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FestiveGlowConfigEntry
from .entity import GlowEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FestiveGlowConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([EnabledSwitch(entry.runtime_data, "enabled")])


class EnabledSwitch(GlowEntity, SwitchEntity):
    """On: the lights follow the schedule. Off: they're left alone."""

    @property
    def is_on(self) -> bool:
        return self.coordinator.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_enabled(False)
