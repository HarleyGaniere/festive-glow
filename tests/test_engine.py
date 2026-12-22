"""Tests for the decision logic."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from custom_components.festive_glow import engine
from custom_components.festive_glow.engine import Inputs, Settings

TZ = ZoneInfo("America/New_York")
DAY = date(2026, 12, 22)


def at(hour: int, minute: int = 0, day: date = DAY) -> datetime:
    return datetime.combine(day, time(hour, minute), TZ)


def sunsets(hour=17, minute=0):
    return {DAY + timedelta(days=n): at(hour, minute, DAY + timedelta(days=n)) for n in range(-3, 4)}


def sunrises(hour=7, minute=45):
    return sunsets(hour, minute)


def decide(now, settings=None, **inputs):
    return engine.decide(settings or Settings(), Inputs(now=now, **inputs))


def test_on_between_start_and_bedtime():
    d = decide(at(12))
    assert d.on is True
    assert d.reason == "On since 07:00 until 22:00"
    assert d.next_change == at(22)


def test_off_after_bedtime_until_start():
    d = decide(at(23))
    assert d.on is False
    assert d.reason == "Off for bedtime until 07:00"
    assert d.next_change == at(7, day=DAY + timedelta(days=1))


def test_off_before_start():
    assert decide(at(6, 59)).on is False
    assert decide(at(7)).on is True
    assert decide(at(22)).on is False


def test_bedtime_after_midnight():
    s = Settings(bed_time=time(0, 30))
    assert decide(at(23, 50), s).on is True
    assert decide(at(0, 10), s).on is True
    assert decide(at(0, 40), s).on is False


def test_sunset_start():
    s = Settings(start_mode=engine.START_SUNSET, sun_offset=-15)
    assert decide(at(16, 40), s, sunsets=sunsets()).on is False
    d = decide(at(16, 45), s, sunsets=sunsets())
    assert d.on is True
    assert d.reason == "On since sunset until 22:00"


def test_sunset_without_sun_data_stays_off():
    s = Settings(start_mode=engine.START_SUNSET)
    assert decide(at(18), s).on is False


def test_wake_alarm_turns_on_early():
    assert decide(at(6, 10)).on is False
    d = decide(at(6, 10), wakes=(at(6),))
    assert d.on is True
    assert d.reason == "On since the alarm at 06:00 until 22:00"


def test_wake_alarm_after_bedtime_turns_on():
    assert decide(at(23, 30), wakes=(at(23),)).on is True


def test_old_wake_alarm_is_replaced_by_bedtime():
    assert decide(at(23), wakes=(at(6),)).on is False


def test_sunrise_turns_outdoor_lights_off():
    s = Settings(start_mode=engine.START_SUNSET, off_at_sunrise=True)
    inputs = {"sunsets": sunsets(), "sunrises": sunrises(), "wakes": (at(6),)}
    assert decide(at(7), s, **inputs).on is True
    d = decide(at(8), s, **inputs)
    assert d.on is False
    assert d.reason == "Off since sunrise until 17:00"


def test_nobody_home():
    d = decide(at(12), away=True)
    assert d.on is False
    assert d.reason == "Off because nobody's home"


def test_alarm_comes_first():
    for kwargs in ({"away": True}, {"override": False}, {"held": True}):
        d = decide(at(23), **kwargs, alarm=True)
        assert d.on is True
        assert d.brightness == 100


def test_override():
    d = decide(at(23), override=True)
    assert d.on is True
    assert d.reason == "Turned on until 07:00"
    assert decide(at(12), override=False).on is False


def test_override_beats_away():
    assert decide(at(12), away=True, override=True).on is True


def test_held_leaves_alone():
    d = decide(at(12), held=True)
    assert d.on is None
    assert d.reason == "Left alone after a manual change until 22:00"


def test_season():
    s = Settings(season=((11, 15), (1, 15)))
    assert decide(at(12), s).on is True
    assert decide(at(12, day=date(2027, 1, 10)), s).on is True
    d = decide(at(12, day=date(2027, 2, 1)), s)
    assert d.on is None
    assert d.reason == "Out of season"
    assert engine.in_season(Settings(season=((12, 1), (12, 31))), date(2026, 11, 30)) is False


def test_brightness_and_wind_down():
    s = Settings(brightness=80, wind_down=30, wind_down_brightness=20)
    d = decide(at(21), s)
    assert d.brightness == 80
    assert d.refresh_at == at(21, 30)
    assert d.next_change == at(22)
    d = decide(at(21, 45), s)
    assert d.on is True
    assert d.brightness == 20
    assert d.reason == "Dimmed before bedtime at 22:00"
    assert d.refresh_at == at(22)


def test_wind_down_off_by_default():
    d = decide(at(21, 59))
    assert d.brightness == 100
    assert d.refresh_at == at(22)


@pytest.mark.parametrize(
    ("text", "value"),
    [("11-15", (11, 15)), ("1-5", (1, 5)), (" 02-29 ", (2, 29))],
)
def test_parse_day(text, value):
    assert engine.parse_day(text) == value


@pytest.mark.parametrize("text", ["", "11/15", "13-01", "02-30", "november"])
def test_parse_day_rejects(text):
    with pytest.raises(ValueError):
        engine.parse_day(text)


def test_parse_clock():
    assert engine.parse_clock("22:00") == time(22)
    assert engine.parse_clock("06:30:00") == time(6, 30)
    with pytest.raises(ValueError):
        engine.parse_clock("25:00")
