import os
import struct

import pytest

from frame import rtc_rx8025 as rx, schedule, sntp
from frame.log import Log


class FakeBus:
    """RX8025T register file behind a busio.I2C-like interface."""

    def __init__(self, regs=None):
        self.regs = bytearray(regs or bytes(16))
        self.locked = False

    def try_lock(self):
        if self.locked:
            return False
        self.locked = True
        return True

    def unlock(self):
        self.locked = False

    def writeto(self, addr, data):
        assert addr == 0x32 and self.locked
        reg = data[0]
        for i, b in enumerate(data[1:]):
            self.regs[reg + i] = b

    def writeto_then_readfrom(self, addr, out, buf):
        assert addr == 0x32 and self.locked
        reg = out[0]
        buf[:] = self.regs[reg:reg + len(buf)]


def test_encode_decode_roundtrip():
    regs = rx.encode(2026, 12, 8, 20, 30, 15, 1)  # a Tuesday
    assert regs == bytes([0x15, 0x30, 0x20, 0x04, 0x08, 0x12, 0x26])
    assert rx.decode(regs) == (2026, 12, 8, 20, 30, 15)


def test_weekday_bits_sunday_is_bit0():
    assert rx.encode(2026, 12, 6, 0, 0, 0, 6)[3] == 0x01  # Sunday
    assert rx.encode(2026, 12, 12, 0, 0, 0, 5)[3] == 0x40  # Saturday


@pytest.mark.parametrize("regs", [bytes([0x60, 0, 0, 1, 1, 1, 0]),
                                  bytes([0, 0, 0x24, 1, 1, 1, 0]),
                                  bytes([0, 0, 0, 1, 0, 1, 0]),
                                  bytes([0, 0, 0, 1, 1, 0x13, 0])])
def test_decode_rejects_garbage(regs):
    assert rx.decode(regs) is None


def test_driver_read_write_and_power_loss_flag():
    bus = FakeBus()
    bus.regs[0x0E] = rx.FLAG_VLF  # fresh battery / power was lost
    clock = rx.RX8025T(bus)
    assert clock.read() is None
    clock.write(2026, 12, 8, 20, 30, 15, 1)
    assert bus.regs[0x0E] & rx.FLAG_VLF == 0
    assert clock.read() == (2026, 12, 8, 20, 30, 15)
    assert not bus.locked


def ntp_reply(unix, mode=4, stratum=2):
    secs = (unix + sntp.NTP_TO_UNIX) & 0xFFFFFFFF
    data = bytearray(48)
    data[0] = (0 << 6) | (4 << 3) | mode
    data[1] = stratum
    data[40:44] = struct.pack(">I", secs)
    return bytes(data)


def test_sntp_parse():
    t = schedule.epoch_from_tuple(2026, 12, 8, 20, 30, 0)
    assert sntp.parse_reply(ntp_reply(t)) == t
    assert sntp.parse_reply(ntp_reply(t, stratum=0)) is None  # kiss-of-death
    assert sntp.parse_reply(ntp_reply(t, mode=3)) is None
    assert sntp.parse_reply(b"short") is None


def test_sntp_after_2036_rollover():
    t = schedule.epoch_from_tuple(2040, 1, 1, 0, 0, 0)
    assert sntp.parse_reply(ntp_reply(t)) == t


def test_request_packet():
    p = sntp.request_packet()
    assert len(p) == 48 and p[0] == 0x23


def test_log_rotates_and_never_raises(tmp_path):
    lines = []
    log = Log(console=lines.append)
    log("before card")  # console only
    path = str(tmp_path / "frame.log")
    log.attach(path)
    for i in range(6000):
        log("message %05d %s" % (i, "x" * 40))
    total = os.path.getsize(path) + os.path.getsize(path + ".1")
    assert total <= 256 * 1024 + 200
    assert open(path).read().rstrip().endswith("x" * 40)
    log.attach(str(tmp_path / "missing" / "dir" / "frame.log"))
    log("still fine")
    assert lines[-1].endswith("still fine")
