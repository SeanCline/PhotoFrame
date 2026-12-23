"""When a photo was taken, as text that sorts by date: "YYYYMMDDHHMMSS".

Sources, best first: the date taken in the photo's EXIF, a date in its file
name, the EXIF change date, the file's modified time. Pure Python.

The EXIF change date ranks below the name because it says when software last
saved the photo. The upload page also puts the file's modified date there for
photos that never had a date taken.
"""

import os
import struct

from frame import schedule

# Phones put the dates well inside the first 2 KB, but the whole EXIF block
# can be 64 KB (it holds a thumbnail), so the rest is read only if needed.
FIRST_READ = 2048

_DATE_TIME, _EXIF_IFD, _TAKEN, _DIGITIZED = 0x0132, 0x8769, 0x9003, 0x9004


def _stamp(digits):
    """Check "YYYYMMDD" plus optional "HHMMSS"; a bad time counts as midnight."""
    y, mo, d = int(digits[:4]), int(digits[4:6]), int(digits[6:8])
    if not (1900 <= y <= 2099 and 1 <= mo <= 12 and 1 <= d <= 31):
        return None
    t = digits[8:14]
    if len(t) < 6 or int(t[:2]) > 23 or int(t[2:4]) > 59 or int(t[4:]) > 59:
        t = "000000"
    return digits[:8] + t


def _exif_stamp(raw):
    """From EXIF's "YYYY:MM:DD HH:MM:SS"; None if blank or malformed."""
    digits = "".join(chr(b) for b in raw if 48 <= b <= 57)
    return _stamp(digits) if len(digits) == 14 else None


def exif_dates(tiff):
    """(taken, changed, complete) from a TIFF block or the start of one.
    complete is False if something lay past the end of tiff."""
    order = {b"II*\x00": "<", b"MM\x00*": ">"}.get(bytes(tiff[:4]))
    if order is None or len(tiff) < 8:
        return None, None, True
    size = len(tiff)
    found = {}
    complete = True
    todo = [struct.unpack(order + "I", tiff[4:8])[0]]
    for ifd in todo:  # grows by the EXIF directory, at most once
        if ifd + 2 > size:
            complete = False
            continue
        count = struct.unpack(order + "H", tiff[ifd:ifd + 2])[0]
        for i in range(count):
            at = ifd + 2 + 12 * i
            if at + 12 > size:
                complete = False
                break
            tag, typ, n, value = struct.unpack(order + "HHII", tiff[at:at + 12])
            if tag == _EXIF_IFD and len(todo) == 1:
                todo.append(value)
            elif tag in (_DATE_TIME, _TAKEN, _DIGITIZED) and typ == 2 and n >= 19:
                if value + 19 > size:
                    complete = False
                else:
                    found[tag] = _exif_stamp(tiff[value:value + 19])
    return found.get(_TAKEN) or found.get(_DIGITIZED), found.get(_DATE_TIME), complete


def read_exif_dates(f):
    """(taken, changed) from open JPEG f; None for each that is missing."""
    if f.read(2) != b"\xff\xd8":
        return None, None
    pos = 2
    while True:
        head = f.read(10)
        if len(head) < 10 or head[0] != 0xFF or head[1] in (0xDA, 0xD9):
            return None, None
        length = (head[2] << 8) | head[3]
        if length < 2:
            return None, None
        if head[1] == 0xE1 and head[4:] == b"Exif\x00\x00":
            break
        pos += 2 + length
        f.seek(pos)
    size = length - 8
    taken, changed, complete = exif_dates(f.read(min(size, FIRST_READ)))
    if not complete and size > FIRST_READ:
        f.seek(pos + 10)
        taken, changed, complete = exif_dates(f.read(size))
    return taken, changed


def from_name(name):
    """The date in names like PXL_20260307_161103123.jpg,
    IMG-20240305-WA0001.jpg or 2024-03-05 14.22.11.jpg; None if there is none."""
    # Runs of digits, with whether a single other character separates each
    # from the run before it.
    runs = []
    end = -9
    i = 0
    while i < len(name):
        start = i
        while i < len(name) and "0" <= name[i] <= "9":
            i += 1
        if i > start:
            runs.append((name[start:i], start - end == 1))
            end = i
        i += 1
    for i in range(len(runs)):
        day = runs[i][0]
        rest = i + 1
        if len(day) == 4 and i + 2 < len(runs):
            (month, near1), (date, near2) = runs[i + 1], runs[i + 2]
            if not (near1 and near2 and len(month) == 2 and len(date) == 2):
                continue
            day += month + date
            rest = i + 3
        if len(day) not in (8, 14):  # e.g. a 13-digit millisecond count
            continue
        while rest < len(runs) and runs[rest][1] and len(day) < 14:
            day += runs[rest][0]
            rest += 1
        stamp = _stamp(day)
        if stamp:
            return stamp
    return None


def from_mtime(t):
    days = t // schedule.DAY
    y, mo, d = schedule.civil_from_days(days)
    s = t - days * schedule.DAY
    return "%04d%02d%02d%02d%02d%02d" % (y, mo, d, s // 3600, s // 60 % 60, s % 60)


def read(path, name):
    """(stamp, source) for the photo at path; source is "photo", "name" or
    "file". Raises OSError if the card can't be read."""
    with open(path, "rb") as f:
        taken, changed = read_exif_dates(f)
    if taken:
        return taken, "photo"
    named = from_name(name)
    if named:
        return named, "name"
    return changed or from_mtime(os.stat(path)[8]), "file"
