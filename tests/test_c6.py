"""Updating the ESP32-C6 from the SD card (frame.c6)."""

import os
import struct

import pytest

from frame import c6
from tools.sim import hardware as sim

OLD = "esp32c6 ESP-Hosted 2.3.2"


def image(version=b"2.12.13", chip=13, desc=0xABCD5432, project=b"network_adapter"):
    head = bytearray(c6.HEAD)
    head[0] = 0xE9
    struct.pack_into("<H", head, 12, chip)
    struct.pack_into("<I", head, 32, desc)
    head[48:48 + len(version)] = version
    head[80:80 + len(project)] = project
    head[1], head[23] = 2, 1  # segments, SHA-256 appended
    struct.pack_into("<I", head, 28, c6.HEAD - 32)
    data = bytes(head) + struct.pack("<II", 0, 3000) + bytes(3000)
    return data + bytes(15 - len(data) % 16) + b"C" + b"H" * 32


class Card:
    def __init__(self, root, data=None, runs=OLD):
        self.root = str(root)
        self.hw = sim.SimHardware(self.root, 0)
        self.hw.c6 = runs
        self.log, self.shown = [], []
        if data is not None:
            (root / c6.NAME).write_bytes(data)

    def update(self):
        return c6.update(self.hw, self.root, self.log.append, self.shown.append)


def test_newer_firmware_is_installed(tmp_path):
    card = Card(tmp_path, image())
    assert card.update()
    assert card.hw.c6_image == image()
    assert "0%" in card.shown[0] and "100%" in card.shown[-1]


@pytest.mark.parametrize("runs", ["2.12.13", "2.13.0", "3.0.0"])
def test_same_or_older_firmware_is_not(tmp_path, runs):
    card = Card(tmp_path, image(), "esp32c6 ESP-Hosted " + runs)
    assert not card.update()
    assert card.hw.c6_image is None and card.shown == []


def test_no_file_leaves_the_c6_alone(tmp_path):
    card = Card(tmp_path)
    card.hw.c6_version = None  # calling it would raise
    assert not card.update()
    assert card.log == []


@pytest.mark.parametrize("data", [
    b"", b"PK\x03\x04" + bytes(200), image(chip=18), image(desc=0), image(project=b"other"),
    image(version=b"v2-dirty"),
])
def test_wrong_files_are_refused(tmp_path, data):
    card = Card(tmp_path, data)
    assert not card.update()
    assert card.hw.c6_image is None and "not updated" in card.log[0]


@pytest.mark.parametrize("missing", [1, 33, 2000, 3000])
def test_a_partial_copy_does_not_use_up_a_try(tmp_path, missing):
    card = Card(tmp_path, image()[:-missing])
    assert not card.update()
    assert "incomplete" in card.log[0]
    assert card.hw.c6_image is None and not os.path.exists(tmp_path / c6.TRIED)


def test_unreadable_version_is_not_a_reason_to_update(tmp_path):
    card = Card(tmp_path, image(), None)
    assert not card.update()
    assert card.hw.c6_image is None


def test_an_update_that_never_takes_is_given_up(tmp_path):
    # The simulated C6 keeps reporting the old version however often it's updated.
    card = Card(tmp_path, image())
    assert [card.update() for _ in range(5)] == [True] * 3 + [False] * 2
    # A different version gets its own tries.
    (tmp_path / c6.NAME).write_bytes(image(b"2.12.14"))
    assert card.update()


def test_failure_is_logged_and_counted(tmp_path):
    card = Card(tmp_path, image())
    card.hw.c6_error = OSError("timed out")
    assert not card.update()
    assert "timed out" in card.log[-1]
    assert os.path.exists(tmp_path / c6.TRIED)
