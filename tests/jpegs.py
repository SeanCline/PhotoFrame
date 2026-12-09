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


SOS = segment(0xDA, bytes([1, 1, 0, 0, 63, 0]))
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


def raw_jpeg(*segments, scan=b"\x00" * 16, eoi=True):
    return b"\xff\xd8" + b"".join(segments) + SOS + scan + (EOI if eoi else b"")
