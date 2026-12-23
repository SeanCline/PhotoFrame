"""Updates the ESP32-C6's Wi-Fi firmware from a file on the SD card.

CircuitPython's driver only works with a C6 whose ESP-Hosted firmware is
about as new as it is, and boards ship with an old one. The C6 writes an
update to its spare partition and checks it before switching over, so a
failed or interrupted update leaves the old firmware running.
"""

import os
import struct

NAME = "esp32c6-hosted-ota.bin"
# Which version was tried and how often. An update that never takes would
# otherwise repeat on every start, since each try ends in a restart.
TRIED = "esp32c6-hosted-ota.tried"
MAX_TRIES = 3

HEAD = 112
APP_MAGIC = 0xE9
APP_DESC_MAGIC = 0xABCD5432
ESP32_C6 = 13


def _text(raw):
    return bytes(raw).split(b"\0")[0].decode()


def parse_version(text):
    """(2, 12, 13) from "2.12.13" or "esp32c6 ESP-Hosted 2.12.13"."""
    return tuple(int(n) for n in text.split(" ")[-1].split("."))


def image_version(head):
    """The version in an app image's first HEAD bytes, or ValueError if the
    C6 couldn't run it."""
    if len(head) < HEAD or head[0] != APP_MAGIC:
        raise ValueError("not ESP32 firmware")
    if struct.unpack_from("<H", head, 12)[0] != ESP32_C6:
        raise ValueError("not for the ESP32-C6")
    # The full-flash esp32c6-hosted.bin starts with a bootloader, which looks
    # the same up to here.
    if struct.unpack_from("<I", head, 32)[0] != APP_DESC_MAGIC:
        raise ValueError("not an update image")
    if _text(head[80:112]) != "network_adapter":
        raise ValueError("not ESP-Hosted")
    return _text(head[48:80])


def image_size(f):
    """How long the app image in `f` should be, from its segment headers."""
    f.seek(0)
    head = f.read(24)
    end = 24
    for _ in range(head[1]):
        f.seek(end)
        segment = f.read(8)
        if len(segment) < 8:
            raise ValueError("incomplete file, copy it again")
        end += 8 + struct.unpack_from("<I", segment, 4)[0]
    end = (end // 16 + 1) * 16  # padded so that a checksum byte comes last
    return end + 32 if head[23] == 1 else end  # and a SHA-256


def _tries(path, version):
    try:
        with open(path) as f:
            tried, count = f.read().split()
        return int(count) if tried == version else 0
    except (OSError, ValueError):
        return 0


def update(hw, root, log, notify):
    """Update the C6 if the card has newer firmware than it runs. Returns True
    if it was updated, and the board then has to be reset."""
    path = root + "/" + NAME
    try:
        size = os.stat(path)[6]
    except OSError:
        return False
    try:
        with open(path, "rb") as f:
            new = image_version(f.read(HEAD))
            # The C6 would refuse a partial copy too, but at the cost of a try.
            if size < image_size(f):
                raise ValueError("incomplete file, copy it again")
        current = hw.c6_version()
        if current is None:
            log("c6: not updated, its version can't be read")
            return False
        if parse_version(new) <= parse_version(current):
            log("c6: %s, no newer firmware on the card" % current)
            return False
        tries = _tries(root + "/" + TRIED, new)
        if tries >= MAX_TRIES:
            log("c6: %s, gave up updating to %s after %d tries (delete %s to try again)"
                % (current, new, tries, TRIED))
            return False
        # Counted beforehand, so that a crash or power cut counts too.
        with open(root + "/" + TRIED, "w") as f:
            f.write("%s %d" % (new, tries + 1))
        log("c6: updating %s to %s" % (current, new))

        shown = [None]

        def progress(sent):
            percent = sent * 10 // size * 10
            if percent != shown[0]:
                shown[0] = percent
                notify("Updating Wi-Fi: %d%%\nKeep the power on" % percent)

        progress(0)
        hw.c6_update(path, progress)
    except Exception as e:
        log("c6: not updated (%s)" % e)
        return False
    log("c6: updated, restarting")
    return True
