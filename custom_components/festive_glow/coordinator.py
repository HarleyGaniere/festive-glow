"""Coordinator: reads the schedule, the alarms and who's home, and switches the lights."""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    STATE_HOME,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    SUN_EVENT_SUNRISE,
    SUN_EVENT_SUNSET,
)
from homeassistant.core import (
    CALLBACK_TYPE,
    Context,
    Event,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_point_in_utc_time,
    async_track_state_change_event,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.sun import get_astral_event_date
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import engine
from .const import (
    CONF_ALARM_MINUTES,
    CONF_ALARM_PANELS,
    CONF_EFFECT,
    CONF_LIGHTS,
    CONF_PEOPLE,
    CONF_WAKE_ALARMS,
    DOMAIN,
    option,
    settings_from_options,
)

_LOGGER = logging.getLogger(__name__)

UPDATE_INTERVAL = timedelta(minutes=1)
# A light changing this soon after one of our commands is taken as it catching
# up, not a person switching it.
SETTLE_TIME = timedelta(seconds=30)
# A wake-up alarm noticed this late still counts (Home Assistant was restarting)
WAKE_GRACE = timedelta(hours=1)
WAKE_KEEP = timedelta(days=2)
HOLD_LIMIT = timedelta(hours=12)  # when there's no next change to wait for
BRIGHTNESS_SLACK = 3  # percent
ALARM_TRIGGERED = "triggered"

STATUS_DISABLED = "Automatic control is off"
STATUS_NO_LIGHTS = "No lights available"


@dataclass
class GlowData:
    """One evaluation."""

    status: str
    decision: engine.Decision | None
    updated: datetime


def _usable(state: State | None) -> bool:
    return state is not None and state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)


def _when(value: str | None) -> datetime | None:
    if not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
    return dt_util.as_utc(parsed)


class GlowCoordinator(DataUpdateCoordinator[GlowData]):
    """Looks after one group of lights."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=UPDATE_INTERVAL,
        )
        self.settings = settings_from_options(entry.options)
        self.lights: list[str] = list(option(entry.options, CONF_LIGHTS))
        self.enabled = True
        self.override: bool | None = None
        self.override_until: datetime | None = None
        self.held_until: datetime | None = None
        self.alarm_until: datetime | None = None
        self.wakes: list[datetime] = []
        self._alarm_was = False
        self._was_away: bool | None = None
        self._applied_at: datetime | None = None
        self._contexts: deque[str] = deque(maxlen=40)
        self._refresh_timer: CALLBACK_TYPE | None = None
        self._wake_timers: dict[str, tuple[datetime, CALLBACK_TYPE]] = {}
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")

    # Saved state

    async def async_load_state(self) -> None:
        saved = await self._store.async_load() or {}
        self.enabled = bool(saved.get("enabled", True))
        self.wakes = [w for w in (_when(v) for v in saved.get("wakes", [])) if w is not None]
        override = saved.get("override")
        until = _when(saved.get("override_until"))
        if isinstance(override, bool) and until is not None:
            self.override, self.override_until = override, until
        self.held_until = _when(saved.get("held_until"))

    def _state_to_save(self) -> dict[str, Any]:
        def iso(at: datetime | None) -> str | None:
            return at.isoformat() if at else None

        return {
            "enabled": self.enabled,
            "wakes": [w.isoformat() for w in self.wakes],
            "override": self.override,
            "override_until": iso(self.override_until),
            "held_until": iso(self.held_until),
        }

    def _save(self) -> None:
        self._store.async_delay_save(self._state_to_save, 5)

    # Listening

    def start_listening(self) -> None:
        options = self.config_entry.options
        watched = list(option(options, CONF_PEOPLE)) + list(option(options, CONF_ALARM_PANELS))

        async def _changed(_event: Event) -> None:
            await self.async_request_refresh()

        if watched:
            self.config_entry.async_on_unload(
                async_track_state_change_event(self.hass, watched, _changed)
            )
        if self.lights:
            self.config_entry.async_on_unload(
                async_track_state_change_event(self.hass, self.lights, self._light_changed)
            )
        alarms = list(option(options, CONF_WAKE_ALARMS))
        if alarms:

            async def _alarm_moved(event: Event) -> None:
                self._watch_wake(event.data["entity_id"])

            self.config_entry.async_on_unload(
                async_track_state_change_event(self.hass, alarms, _alarm_moved)
            )
            for entity_id in alarms:
                self._watch_wake(entity_id)
        self.config_entry.async_on_unload(self._cancel_timers)

    @callback
    def _cancel_timers(self) -> None:
        if self._refresh_timer:
            self._refresh_timer()
            self._refresh_timer = None
        for _at, cancel in self._wake_timers.values():
            cancel()
        self._wake_timers.clear()

    @callback
    def _watch_wake(self, entity_id: str) -> None:
        """Wake up right when this alarm rings."""
        state = self.hass.states.get(entity_id)
        at = _when(state.state) if _usable(state) else None
        current = self._wake_timers.get(entity_id)
        if current and current[0] == at:
            return
        if current:
            current[1]()
            self._wake_timers.pop(entity_id)
        if at is None or at <= dt_util.utcnow():
            return

        async def _rang(_now: datetime) -> None:
            self._wake_timers.pop(entity_id, None)
            self._note_wake(at)
            await self.async_request_refresh()

        self._wake_timers[entity_id] = (at, async_track_point_in_utc_time(self.hass, _rang, at))

    def _note_wake(self, at: datetime) -> None:
        if at not in self.wakes:
            self.wakes.append(at)
            self.wakes.sort()
            self._save()

    async def _light_changed(self, event: Event) -> None:
        """Leave the lights alone until the next change when someone switches them by hand."""
        old: State | None = event.data.get("old_state")
        new: State | None = event.data.get("new_state")
        if not self.enabled or not _usable(old) or not _usable(new) or old.state == new.state:
            return
        if event.context.id in self._contexts:
            return
        now = dt_util.utcnow()
        if self._applied_at and now - self._applied_at < SETTLE_TIME:
            return
        decision = self.data.decision if self.data else None
        if decision is None or decision.on is None or self.override is not None:
            return
        if (new.state == STATE_ON) == decision.on:
            return
        self.held_until = decision.next_change or now + HOLD_LIMIT
        self._save()
        _LOGGER.debug("%s was switched by hand; leaving it until %s", new.entity_id, self.held_until)
        await self.async_request_refresh()

    # Controls

    async def async_set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        self.held_until = None
        self._save()
        await self.async_refresh()

    async def async_set_override(self, on: bool) -> None:
        """Turn on (or off) now, until the next scheduled change."""
        decision = self.data.decision if self.data else None
        self.override = on
        self.override_until = (decision.next_change if decision else None) or (
            dt_util.utcnow() + HOLD_LIMIT
        )
        self.held_until = None
        self._save()
        await self.async_refresh()

    async def async_resume(self) -> None:
        """Go back to the schedule."""
        self.override = self.override_until = self.held_until = None
        self._save()
        await self.async_refresh()

    # Reading

    def _away(self) -> bool:
        people = option(self.config_entry.options, CONF_PEOPLE)
        if not people:
            return False
        for entity_id in people:
            state = self.hass.states.get(entity_id)
            if not _usable(state) or state.state == STATE_HOME:
                return False  # unknown counts as home, to be safe
        return True

    def _alarm(self, now: datetime) -> bool:
        panels = option(self.config_entry.options, CONF_ALARM_PANELS)
        triggered = any(
            (state := self.hass.states.get(p)) is not None and state.state == ALARM_TRIGGERED
            for p in panels
        )
        if triggered:
            self.alarm_until = None
        elif self._alarm_was:
            minutes = int(option(self.config_entry.options, CONF_ALARM_MINUTES))
            self.alarm_until = now + timedelta(minutes=minutes) if minutes > 0 else None
        self._alarm_was = triggered
        if self.alarm_until and now >= self.alarm_until:
            self.alarm_until = None
        return triggered or self.alarm_until is not None

    def _check_wakes(self, now: datetime) -> None:
        """Catch an alarm that rang while its timer wasn't set, and forget old ones."""
        for entity_id in option(self.config_entry.options, CONF_WAKE_ALARMS):
            state = self.hass.states.get(entity_id)
            at = _when(state.state) if _usable(state) else None
            if at is not None and at <= now and now - at <= WAKE_GRACE:
                self._note_wake(at)
        kept = [w for w in self.wakes if now - w <= WAKE_KEEP]
        if kept != self.wakes:
            self.wakes = kept
            self._save()

    def _sun(self, event: str, day: date) -> datetime | None:
        at = get_astral_event_date(self.hass, event, day)
        return dt_util.as_local(at) if at else None

    # Deciding

    async def _async_update_data(self) -> GlowData:
        now = dt_util.utcnow()
        local = dt_util.as_local(now)
        if self.override_until and now >= self.override_until:
            self.override = self.override_until = None
            self._save()
        if self.held_until and now >= self.held_until:
            self.held_until = None
            self._save()
        self._check_wakes(now)
        alarm = self._alarm(now)
        away = self._away()
        if away and self._was_away is False and (self.override is not None or self.held_until):
            self.override = self.override_until = self.held_until = None  # everyone just left
            self._save()
        self._was_away = away

        days = [local.date() + timedelta(days=n) for n in range(-3, 4)]
        decision = engine.decide(
            self.settings,
            engine.Inputs(
                now=local,
                sunsets={d: s for d in days if (s := self._sun(SUN_EVENT_SUNSET, d))},
                sunrises={d: s for d in days if (s := self._sun(SUN_EVENT_SUNRISE, d))},
                wakes=tuple(dt_util.as_local(w) for w in self.wakes),
                away=away,
                alarm=alarm,
                override=self.override,
                held=self.held_until is not None,
            ),
        )
        self._schedule_change(decision, now)

        if not self.enabled:
            return GlowData(STATUS_DISABLED, decision, now)
        if decision.on is None:
            return GlowData(decision.reason, decision, now)
        states = [s for e in self.lights if _usable(s := self.hass.states.get(e))]
        if not states:
            return GlowData(STATUS_NO_LIGHTS, decision, now)
        try:
            for state in states:
                await self._apply(state, decision)
        except HomeAssistantError as err:
            _LOGGER.warning("Couldn't switch the lights: %s", err)
            return GlowData(f"Couldn't switch the lights: {err}", decision, now)
        return GlowData(decision.reason, decision, now)

    def _schedule_change(self, decision: engine.Decision, now: datetime) -> None:
        """Change exactly when the next change is due, not up to a minute later."""
        moments = [m for m in (decision.refresh_at, self.alarm_until) if m is not None]
        if self._refresh_timer:
            self._refresh_timer()
            self._refresh_timer = None
        if not moments:
            return
        at = dt_util.as_utc(min(moments))
        if at <= now:
            return

        async def _due(_now: datetime) -> None:
            self._refresh_timer = None
            await self.async_request_refresh()

        self._refresh_timer = async_track_point_in_utc_time(self.hass, _due, at)

    # Acting

    @staticmethod
    def _dims(state: State) -> bool:
        modes = state.attributes.get("supported_color_modes") or []
        return state.domain == "light" and any(m != "onoff" for m in modes)

    def _matches(self, state: State, decision: engine.Decision) -> bool:
        on = state.state == STATE_ON
        if not decision.on:
            return not on
        if not on:
            return False
        if self._dims(state) and decision.brightness is not None:
            current = state.attributes.get("brightness")
            if current is None:
                return False
            return abs(current / 255 * 100 - decision.brightness) <= BRIGHTNESS_SLACK
        return True

    async def _apply(self, state: State, decision: engine.Decision) -> None:
        if self._matches(state, decision):
            return
        domain = state.domain if state.domain in ("light", "switch", "input_boolean") else None
        service = "turn_on" if decision.on else "turn_off"
        data: dict[str, Any] = {"entity_id": state.entity_id}
        if decision.on and domain == "light":
            if self._dims(state) and decision.brightness is not None:
                data["brightness_pct"] = decision.brightness
            effect = self.config_entry.options.get(CONF_EFFECT)
            if effect and effect in (state.attributes.get("effect_list") or []):
                data["effect"] = effect
        context = Context()
        self._contexts.append(context.id)
        await self.hass.services.async_call(
            domain or "homeassistant", service, data, blocking=True, context=context
        )
        self._applied_at = dt_util.utcnow()
