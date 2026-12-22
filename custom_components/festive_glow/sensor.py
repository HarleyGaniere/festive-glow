"""Sensor: what the lights are doing and why."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import FestiveGlowConfigEntry, engine
from .entity import GlowEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: FestiveGlowConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([StatusSensor(entry.runtime_data, "status")])


def _iso(at: datetime | None) -> str | None:
    return dt_util.as_local(at).isoformat() if at else None


class StatusSensor(GlowEntity, SensorEntity):
    """What the lights are set to do, and why."""

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.status[:255] if self.coordinator.data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.coordinator
        decision = c.data.decision if c.data else None
        on = None if decision is None or decision.on is None else decision.on
        return {
            "lights_on": on,
            "brightness": decision.brightness if decision and on else None,
            "next_change": _iso(decision.next_change) if decision else None,
            "turned_on_or_off_until": _iso(c.override_until),
            "left_alone_until": _iso(c.held_until),
            "alarm_until": _iso(c.alarm_until),
            "in_season": engine.in_season(c.settings, dt_util.now().date()),
            "last_wake_alarm": _iso(c.wakes[-1]) if c.wakes else None,
        }
