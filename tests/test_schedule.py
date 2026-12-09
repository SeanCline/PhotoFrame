import calendar
import datetime as dt

import pytest

from frame import schedule as s
from frame.config import Config, defaults


def utc(*a):
    return calendar.timegm(dt.datetime(*a).timetuple())


def test_calendar_roundtrip_matches_stdlib():
    for days in range(-800, 80000, 37):
        d = dt.date(1970, 1, 1) + dt.timedelta(days=days)
        assert s.civil_from_days(days) == (d.year, d.month, d.day)
        assert s.days_from_civil(d.year, d.month, d.day) == days
        assert s.weekday(days) == d.weekday()


@pytest.mark.parametrize("year,march,nov", [
    (2026, 8, 1), (2027, 14, 7), (2028, 12, 5), (2030, 10, 3),
])
def test_dst_sundays(year, march, nov):
    assert s.civil_from_days(s.nth_sunday(year, 3, 2)) == (year, 3, march)
    assert s.civil_from_days(s.nth_sunday(year, 11, 1)) == (year, 11, nov)


EST = -5


@pytest.mark.parametrize("when,expected_hour", [
    # 2026: DST from Sun Mar 8 07:00 UTC to Sun Nov 1 06:00 UTC (Eastern)
    (utc(2026, 3, 8, 6, 59, 59), 1),
    (utc(2026, 3, 8, 7, 0, 0), 3),  # 02:00 EST jumps to 03:00 EDT
    (utc(2026, 7, 4, 16, 0, 0), 12),
    (utc(2026, 11, 1, 5, 59, 59), 1),  # 01:59:59 EDT
    (utc(2026, 11, 1, 6, 0, 0), 1),  # 01:00 EST again
    (utc(2026, 12, 31, 23, 0, 0), 18),
])
def test_us_eastern_transitions(when, expected_hour):
    assert s.local_time(when, EST, "us")[3] == expected_hour


def test_dst_none_never_shifts():
    assert s.local_time(utc(2026, 7, 4, 16), EST, "none")[3] == 11


def test_fractional_offset_and_date_rollover():
    lt = s.local_time(utc(2026, 12, 31, 20, 0), 5.5, "none")
    assert lt[:5] == (2027, 1, 1, 1, 30)


def test_pacific_dst_start():
    assert s.local_time(utc(2026, 3, 8, 10, 0), -8, "us")[3] == 3


@pytest.mark.parametrize("on,off,minute,expected", [
    (420, 1320, 419, False), (420, 1320, 420, True), (420, 1320, 1319, True),
    (420, 1320, 1320, False),
    (1320, 420, 1400, True), (1320, 420, 100, True), (1320, 420, 600, False),
    (500, 500, 0, True), (500, 500, 500, True),
])
def test_display_window(on, off, minute, expected):
    assert s.display_on(minute, on, off) is expected


def test_display_on_at_with_config():
    cfg = Config(defaults())  # 07:00-22:00, UTC-5, US DST
    assert s.display_on_at(utc(2026, 7, 4, 12, 0), cfg) is True  # 08:00 EDT
    assert s.display_on_at(utc(2026, 7, 4, 10, 30), cfg) is False  # 06:30 EDT
    assert s.display_on_at(utc(2026, 1, 15, 11, 30), cfg) is False  # 06:30 EST


def test_invalid_clock_keeps_display_on():
    cfg = Config(defaults())
    assert s.display_on_at(utc(2000, 1, 1, 3, 0), cfg) is True
    assert not s.time_is_valid(utc(2025, 12, 31, 23, 59))


def test_epoch_from_tuple():
    assert s.epoch_from_tuple(2026, 12, 8, 20, 25, 1) == utc(2026, 12, 8, 20, 25, 1)
