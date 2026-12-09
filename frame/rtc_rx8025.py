"""Minimal driver for the Epson RX8025T real-time clock (board RTC, I2C 0x32).

The clock holds UTC. Register map (RX8025T application manual):
  0x00-0x06  sec, min, hour (24 h), weekday (one-hot), day, month, year 00-99, BCD
  0x0E       flags: bit 1 VLF set when supply voltage dropped (time invalid)
  0x0F       control
The conversion functions are pure and tested on CPython; read/write need a
busio.I2C (or anything with the same try_lock/writeto/writeto_then_readfrom).
"""

ADDRESS = 0x32
REG_TIME = 0x00
REG_FLAG = 0x0E
FLAG_VLF = 0x02


def _bcd(v):
    return ((v // 10) << 4) | (v % 10)


def _unbcd(b):
    return (b >> 4) * 10 + (b & 0x0F)


def encode(y, mo, d, h, mi, s, weekday):
    """Register bytes 0x00-0x06. weekday: Monday = 0, as schedule.weekday()."""
    if not 2000 <= y <= 2099:
        raise ValueError("year out of range")
    # The RTC numbers weekdays from Sunday = bit 0.
    return bytes([_bcd(s), _bcd(mi), _bcd(h), 1 << ((weekday + 1) % 7),
                  _bcd(d), _bcd(mo), _bcd(y - 2000)])


def decode(regs):
    """(y, mo, d, h, mi, s) from register bytes 0x00-0x06, or None if they
    are not a valid time."""
    s, mi, h = _unbcd(regs[0] & 0x7F), _unbcd(regs[1] & 0x7F), _unbcd(regs[2] & 0x3F)
    d, mo, y = _unbcd(regs[4] & 0x3F), _unbcd(regs[5] & 0x1F), 2000 + _unbcd(regs[6])
    if not (s < 60 and mi < 60 and h < 24 and 1 <= d <= 31 and 1 <= mo <= 12):
        return None
    return y, mo, d, h, mi, s


class RX8025T:
    def __init__(self, i2c, address=ADDRESS):
        self.i2c = i2c
        self.address = address

    def _read(self, reg, n):
        buf = bytearray(n)
        while not self.i2c.try_lock():
            pass
        try:
            self.i2c.writeto_then_readfrom(self.address, bytes([reg]), buf)
        finally:
            self.i2c.unlock()
        return buf

    def _write(self, reg, data):
        while not self.i2c.try_lock():
            pass
        try:
            self.i2c.writeto(self.address, bytes([reg]) + bytes(data))
        finally:
            self.i2c.unlock()

    def read(self):
        """UTC (y, mo, d, h, mi, s), or None when the clock lost power and its
        time cannot be trusted."""
        if self._read(REG_FLAG, 1)[0] & FLAG_VLF:
            return None
        return decode(self._read(REG_TIME, 7))

    def write(self, y, mo, d, h, mi, s, weekday):
        self._write(REG_TIME, encode(y, mo, d, h, mi, s, weekday))
        flags = self._read(REG_FLAG, 1)[0]
        self._write(REG_FLAG, [flags & ~FLAG_VLF & 0xFF])
