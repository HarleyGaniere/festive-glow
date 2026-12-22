"""The decisions, with no Home Assistant in them, so they're easy to test."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

# When the lights come on each day
START_TIME = "time"
START_SUNSET = "sunset"
START_MODES = [START_TIME, START_SUNSET]

# What a scheduled change is
KIND_START = "start"
KIND_WAKE = "wake"
KIND_BEDTIME = "bedtime"
KIND_SUNRISE = "sunrise"

# How many days either side of today to look at
DAYS_AROUND = 2


@dataclass(frozen=True)
class Settings:
    """How one group of lights should behave."""

    start_mode: str = START_TIME
    start_time: time = time(7, 0)
    sun_offset: int = 0  # minutes after sunset; negative for before
    bed_time: time = time(22, 0)
    off_at_sunrise: bool = False
    brightness: int = 100
    wind_down: int = 0  # minutes before bedtime to dim; 0 never dims
    wind_down_brightness: int = 30
    season: tuple[tuple[int, int], tuple[int, int]] | None = None  # (month, day) to (month, day)


@dataclass(frozen=True)
class Inputs:
    """What's going on right now."""

    now: datetime  # local time, with its time zone
    sunsets: dict[date, datetime] = field(default_factory=dict)
    sunrises: dict[date, datetime] = field(default_factory=dict)
    wakes: tuple[datetime, ...] = ()  # when wake-up alarms rang
    away: bool = False
    alarm: bool = False  # a security alarm is going off
    override: bool | None = None  # Turn on or Turn off was pressed: on or off until the next change
    held: bool = False  # someone switched the lights by hand: leave them alone until the next change


@dataclass(frozen=True)
class Event:
    """A moment the lights turn on or off."""

    at: datetime
    on: bool
    kind: str


@dataclass(frozen=True)
class Decision:
    """What the lights should do, and why."""

    on: bool | None  # None: leave the lights alone
    brightness: int | None  # for lights that can dim
    reason: str
    next_change: datetime | None  # the next scheduled on or off
    refresh_at: datetime | None  # the next moment anything changes, dimming included


def parse_clock(value: str | time) -> time:
    """'22:00' or '22:00:00' to a time."""
    if isinstance(value, time):
        return value
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})(?::(\d{2}))?\s*", str(value))
    if not match:
        raise ValueError(f"{value!r} isn't a time like 22:00")
    hour, minute, second = int(match[1]), int(match[2]), int(match[3] or 0)
    if hour > 23 or minute > 59 or second > 59:
        raise ValueError(f"{value!r} isn't a time like 22:00")
    return time(hour, minute, second)


def parse_day(value: str) -> tuple[int, int]:
    """'11-20' (November 20) to (11, 20)."""
    match = re.fullmatch(r"\s*(\d{1,2})-(\d{1,2})\s*", str(value or ""))
    if not match:
        raise ValueError(f"{value!r} isn't a date like 11-20 (month-day)")
    month, day = int(match[1]), int(match[2])
    try:
        date(2024, month, day)  # a leap year, so 02-29 is allowed
    except ValueError:
        raise ValueError(f"{value!r} isn't a real date (month-day)") from None
    return month, day


def in_season(settings: Settings, day: date) -> bool:
    if settings.season is None:
        return True
    start, end = settings.season
    today = (day.month, day.day)
    if start <= end:
        return start <= today <= end
    return today >= start or today <= end  # crosses New Year


def clock(at: datetime) -> str:
    return at.strftime("%H:%M")


def events(settings: Settings, inputs: Inputs) -> list[Event]:
    """Every scheduled on and off around now, oldest first; off wins a tie."""
    now = inputs.now
    found: list[Event] = []
    for offset in range(-DAYS_AROUND, DAYS_AROUND + 1):
        day = now.date() + timedelta(days=offset)
        if settings.start_mode == START_SUNSET:
            if (sunset := inputs.sunsets.get(day)) is not None:
                at = sunset + timedelta(minutes=settings.sun_offset)
                found.append(Event(at, True, KIND_START))
        else:
            found.append(Event(datetime.combine(day, settings.start_time, now.tzinfo), True, KIND_START))
        found.append(Event(datetime.combine(day, settings.bed_time, now.tzinfo), False, KIND_BEDTIME))
        if settings.off_at_sunrise and (sunrise := inputs.sunrises.get(day)) is not None:
            found.append(Event(sunrise, False, KIND_SUNRISE))
    found += [Event(at, True, KIND_WAKE) for at in inputs.wakes]
    return sorted(found, key=lambda e: (e.at, not e.on))


def _since(event: Event | None, settings: Settings) -> str:
    if event is None:
        return "Off"
    if event.kind == KIND_WAKE:
        return f"On since the alarm at {clock(event.at)}"
    if event.kind == KIND_START:
        return "On since sunset" if settings.start_mode == START_SUNSET else f"On since {clock(event.at)}"
    if event.kind == KIND_SUNRISE:
        return "Off since sunrise"
    return "Off for bedtime"


def decide(settings: Settings, inputs: Inputs) -> Decision:
    now = inputs.now
    timeline = events(settings, inputs)
    past = [e for e in timeline if e.at <= now]
    future = [e for e in timeline if e.at > now]
    last = past[-1] if past else None
    scheduled = bool(last and last.on)
    # The next time the schedule actually flips (another "on" while on changes nothing)
    next_change = next((e.at for e in future if e.on != scheduled), None)
    next_on = next((e.at for e in future if e.on), None)

    def until(at: datetime | None) -> str:
        return f" until {clock(at)}" if at else ""

    def done(on: bool | None, brightness: int | None, reason: str, refresh: datetime | None = None):
        moments = [m for m in (next_change, refresh) if m is not None]
        return Decision(on, brightness, reason, next_change, min(moments) if moments else None)

    if inputs.alarm:
        return done(True, 100, "On because an alarm is going off")
    if inputs.override is not None:
        word = "on" if inputs.override else "off"
        return done(inputs.override, settings.brightness, f"Turned {word}{until(next_change)}")
    if inputs.held:
        return done(None, None, f"Left alone after a manual change{until(next_change)}")
    if not in_season(settings, now.date()):
        return done(None, None, "Out of season")
    if inputs.away:
        return done(False, None, "Off because nobody's home")

    if not scheduled:
        return done(False, None, f"{_since(last, settings)}{until(next_on)}")

    brightness = settings.brightness
    reason = f"{_since(last, settings)}{until(next_change)}"
    dim_at = None
    bedtime = next((e for e in future if e.kind == KIND_BEDTIME), None)
    if settings.wind_down > 0 and bedtime is not None and bedtime.at == next_change:
        dim_at = bedtime.at - timedelta(minutes=settings.wind_down)
        if now >= dim_at:
            brightness = min(brightness, settings.wind_down_brightness)
            reason = f"Dimmed before bedtime at {clock(bedtime.at)}"
            dim_at = None
    return done(True, brightness, reason, dim_at)
