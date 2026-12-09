"""Local time from UTC (with the US DST rule) and display on/off windows. Pure Python.

All times are integer seconds since 1970-01-01 UTC. The RTC holds UTC, so
DST changes never require writing the clock. Integer-only arithmetic: epoch
seconds exceed CircuitPython's float precision.
"""

DAY = 86400

# Calendar maths after Howard Hinnant's days_from_civil / civil_from_days.


def days_from_civil(y, m, d):
    if m <= 2:
        y -= 1
    era = y // 400  # Python floors, so no C-style negative adjustment
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def civil_from_days(z):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    if m <= 2:
        y += 1
    return y, m, d


def weekday(days):
    """Monday = 0, for days since 1970-01-01 (a Thursday)."""
    return (days + 3) % 7


def nth_sunday(year, month, n):
    first = days_from_civil(year, month, 1)
    return first + (6 - weekday(first)) % 7 + 7 * (n - 1)


# An RTC that lost power reads 2000-01-01; anything earlier than this is not a
# real time, and the display schedule should not act on it.
MIN_VALID_UTC = days_from_civil(2026, 1, 1) * DAY


def time_is_valid(utc):
    return utc >= MIN_VALID_UTC


def us_dst_active(utc, std_offset):
    """US rule: from 02:00 standard time on the second Sunday in March to
    02:00 daylight time (01:00 standard) on the first Sunday in November."""
    year = civil_from_days((utc + std_offset) // DAY)[0]
    start = nth_sunday(year, 3, 2) * DAY + 2 * 3600 - std_offset
    end = nth_sunday(year, 11, 1) * DAY + 1 * 3600 - std_offset
    return start <= utc < end


def offset_seconds(utc, utc_offset_hours, dst):
    std = int(round(utc_offset_hours * 60)) * 60
    if dst == "us" and us_dst_active(utc, std):
        return std + 3600
    return std


def local_time(utc, utc_offset_hours, dst):
    """(year, month, day, hour, minute, second, weekday) in local time."""
    t = utc + offset_seconds(utc, utc_offset_hours, dst)
    days = t // DAY
    secs = t - days * DAY
    y, m, d = civil_from_days(days)
    return y, m, d, secs // 3600, (secs // 60) % 60, secs % 60, weekday(days)


def minute_of_day(utc, utc_offset_hours, dst):
    lt = local_time(utc, utc_offset_hours, dst)
    return lt[3] * 60 + lt[4]


def display_on(minute, on_minute, off_minute):
    """Whether the display should be lit. Equal on/off means always on;
    off earlier than on means the on-window crosses midnight."""
    if on_minute == off_minute:
        return True
    if on_minute < off_minute:
        return on_minute <= minute < off_minute
    return minute >= on_minute or minute < off_minute


def display_on_at(utc, cfg):
    """Schedule decision for a Config. Without a valid clock, stay on: a lit
    frame at night beats a dark one all day."""
    if not time_is_valid(utc):
        return True
    m = minute_of_day(utc, cfg.utc_offset_hours, cfg.dst)
    return display_on(m, cfg.display_on, cfg.display_off)


def epoch_from_tuple(y, mo, d, h=0, mi=0, s=0):
    """UTC seconds for a calendar time (for converting RTC/NTP struct_times)."""
    return days_from_civil(y, mo, d) * DAY + h * 3600 + mi * 60 + s
