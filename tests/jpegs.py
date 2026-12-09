"""Builders for test JPEGs: real ones via Pillow, edge cases from raw bytes."""

import io
import struct

from PIL import Image


def pillow_jpeg(w=64, h=48, orientation=None, mode="RGB", **save):
    img = Image.new(mode, (w, h), "red" if mode == "RGB" else 128)
    kw = {"format": "JPEG", "quality": 80}
    kw.update(save)
    if orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = orientation
        kw["exif"] = exif.tobytes()
    buf = io.BytesIO()
    img.save(buf, **kw)
    return buf.getvalue()


def segment(marker, body):
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


def sof(marker=0xC0, w=100, h=80, precision=8, comps=((1, 0x22), (2, 0x11), (3, 0x11))):
    body = bytes([precision]) + struct.pack(">HHB", h, w, len(comps))
    for cid, samp in comps:
        body += bytes([cid, samp, 0])
    return segment(marker, body)


def sos(tables=(0x00, 0x11, 0x11)):
    body = bytes([len(tables)])
    for i, t in enumerate(tables):
        body += bytes([i + 1, t])
    return segment(0xDA, body + bytes([0, 63, 0]))


SOS = sos()
EOI = b"\xff\xd9"


def exif_app1(orientation, endian=">", typ=3, extra_entries=()):
    e = endian
    entries = list(extra_entries) + [(0x0112, typ, 1, orientation)]
    ifd = struct.pack(e + "H", len(entries))
    for tag, t, n, v in entries:
        ifd += struct.pack(e + "HHI", tag, t, n) + struct.pack(e + "H", v) + b"\x00\x00"
    ifd += b"\x00\x00\x00\x00"
    tiff = (b"MM" if e == ">" else b"II") + struct.pack(e + "HI", 42, 8) + ifd
    return segment(0xE1, b"Exif\x00\x00" + tiff)


# Counts of the standard (Annex K) Huffman tables; symbol values only need to
# be plausible for a header walk.
DC_BITS = bytes([0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0])
AC_BITS = bytes([0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 0x7D])


def dqt(*ids, precision=0):
    return segment(0xDB, b"".join(bytes([precision << 4 | i]) + bytes([1] * 64 * (precision + 1))
                                  for i in ids))


def dht_table(tc_th, bits):
    n = sum(bits)
    values = bytes(range(12)) if tc_th >> 4 == 0 else bytes(i % 256 for i in range(n))
    return bytes([tc_th]) + bits + values[:n]


def dht(*tables):
    return segment(0xC4, b"".join(dht_table(t, DC_BITS if t >> 4 == 0 else AC_BITS)
                                  for t in tables))


STANDARD_TABLES = (dqt(0, 1), dht(0x00, 0x10, 0x01, 0x11))


def raw_jpeg(*segments, scan=b"\x00" * 16, eoi=True, tables=STANDARD_TABLES):
    return (b"\xff\xd8" + b"".join(tables) + b"".join(segments) + SOS + scan
            + (EOI if eoi else b""))
