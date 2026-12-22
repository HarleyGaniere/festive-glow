"""Buttons: Turn on, Turn off, and Back to schedule."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import FestiveGlowConfigEntry
from .entity import GlowEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FestiveGlowConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(
        [
            OverrideButton(coordinator, "turn_on", on=True),
            OverrideButton(coordinator, "turn_off", on=False),
            ResumeButton(coordinator, "resume"),
        ]
    )


class OverrideButton(GlowEntity, ButtonEntity):
    """Turn the lights on (or off) now, until the next scheduled change."""

    def __init__(self, coordinator, key: str, *, on: bool) -> None:
        super().__init__(coordinator, key)
        self._on = on

    async def async_press(self) -> None:
        await self.coordinator.async_set_override(self._on)


class ResumeButton(GlowEntity, ButtonEntity):
    """Go back to the schedule right away."""

    async def async_press(self) -> None:
        await self.coordinator.async_resume()
