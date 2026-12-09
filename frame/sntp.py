"""One-shot SNTP client: the frame's only outbound traffic.

Written here rather than using adafruit_ntp to keep the dependency list to
what the frame needs and to control the timeout. The packet functions are
pure; query() needs a socketpool (or CPython's socket module).
"""

import struct

NTP_PORT = 123
NTP_TO_UNIX = 2208988800  # seconds from 1900-01-01 to 1970-01-01


def request_packet():
    # LI=0, VN=4, Mode=3 (client); everything else zero.
    return bytes([0x23]) + bytes(47)


def parse_reply(data):
    """UTC seconds since 1970 from a server reply, or None if unusable."""
    if len(data) < 48:
        return None
    mode = data[0] & 7
    stratum = data[1]
    if mode != 4 or not 1 <= stratum <= 15:  # 0 = kiss-of-death, 16 = unsynchronised
        return None
    secs = struct.unpack(">I", data[40:44])[0]
    if secs == 0:
        return None
    unix = secs - NTP_TO_UNIX
    if unix < 0:  # NTP era 1 begins in 2036
        unix += 1 << 32
    return unix


def query(pool, server, timeout_s=5.0):
    """UTC seconds from server, or raises OSError/ValueError."""
    addr = pool.getaddrinfo(server, NTP_PORT)[0][-1]
    s = pool.socket(pool.AF_INET, pool.SOCK_DGRAM)
    try:
        s.settimeout(timeout_s)
        s.sendto(request_packet(), addr)
        buf = bytearray(48)
        n = s.recv_into(buf)
        t = parse_reply(bytes(buf[:n]))
        if t is None:
            raise ValueError("unusable NTP reply")
        return t
    finally:
        s.close()
