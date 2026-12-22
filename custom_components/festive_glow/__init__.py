"""Festive Glow: switch holiday lights on and off around your day."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.start import async_at_started

from .const import PLATFORMS
from .coordinator import GlowCoordinator

type FestiveGlowConfigEntry = ConfigEntry[GlowCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: FestiveGlowConfigEntry) -> bool:
    """Set up one group of lights."""
    coordinator = GlowCoordinator(hass, entry)
    await coordinator.async_load_state()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    coordinator.start_listening()

    async def _started(_hass: HomeAssistant) -> None:
        await coordinator.async_request_refresh()

    if not hass.is_running:  # booting: look again once the lights have loaded
        entry.async_on_unload(async_at_started(hass, _started))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FestiveGlowConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload(hass: HomeAssistant, entry: FestiveGlowConfigEntry) -> None:
    """Reload when the options change so the new settings apply."""
    await hass.config_entries.async_reload(entry.entry_id)
