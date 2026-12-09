"""JPEG header inspection: frame type, dimensions, EXIF orientation.

Walks markers from SOI to the first SOS without decoding anything, so it is
cheap enough to run on every photo before handing it to jpegio. Pure Python.

The accepted format mirrors what the on-device software decoder (TJpgDec,
behind jpegio) handles: 8-bit baseline/extended-sequential Huffman, 1 or 3
components, luma sampling 1x1, 2x1 or 2x2 and chroma 1x1. Re-check these
limits against the CircuitPython build in milestone 2.
"""

import struct


class JpegError(Exception):
    """The file is not a JPEG this frame can show. str(e) says why."""


class JpegInfo:
    def __init__(self, width, height, orientation, sof, components):
        self.width = width
        self.height = height
        self.orientation = orientation  # EXIF 1..8
        self.sof = sof  # 0xC0 or 0xC1
        self.components = components


_UNSUPPORTED_SOF = {
    0xC2: "progressive JPEG",
    0xC3: "lossless JPEG",
    0xC5: "hierarchical JPEG",
    0xC6: "hierarchical progressive JPEG",
    0xC7: "hierarchical lossless JPEG",
    0xC9: "arithmetic-coded JPEG",
    0xCA: "arithmetic-coded progressive JPEG",
    0xCB: "arithmetic-coded lossless JPEG",
    0xCD: "arithmetic-coded hierarchical JPEG",
    0xCE: "arithmetic-coded hierarchical progressive JPEG",
    0xCF: "arithmetic-coded hierarchical lossless JPEG",
}

_LUMA_SAMPLING = (0x11, 0x21, 0x22)
TAIL_SCAN_BYTES = 1024


class _Reader:
    # Tracks the position itself and seeks absolutely, because relative
    # seeks are not guaranteed on every CircuitPython filesystem.
    def __init__(self, f):
        self.f = f
        self.pos = f.tell()

    def read(self, n):
        data = self.f.read(n)
        if data is None or len(data) < n:
            raise JpegError("truncated header")
        self.pos += n
        return data

    def byte(self):
        return self.read(1)[0]

    def u16(self):
        return struct.unpack(">H", self.read(2))[0]

    def skip(self, n):
        self.pos += n
        self.f.seek(self.pos)


def exif_orientation(tiff):
    """Orientation (1..8) from the TIFF block of an Exif APP1; 1 if absent or malformed."""
    if len(tiff) < 8:
        return 1
    if tiff[:2] == b"II":
        e = "<"
    elif tiff[:2] == b"MM":
        e = ">"
    else:
        return 1
    if struct.unpack(e + "H", tiff[2:4])[0] != 42:
        return 1
    ifd = struct.unpack(e + "I", tiff[4:8])[0]
    if ifd + 2 > len(tiff):
        return 1
    count = struct.unpack(e + "H", tiff[ifd:ifd + 2])[0]
    for i in range(count):
        at = ifd + 2 + 12 * i
        if at + 12 > len(tiff):
            return 1
        tag, typ, n = struct.unpack(e + "HHI", tiff[at:at + 8])
        if tag == 0x0112:
            if typ != 3 or n < 1:  # SHORT
                return 1
            v = struct.unpack(e + "H", tiff[at + 8:at + 10])[0]
            return v if 1 <= v <= 8 else 1
    return 1


def _check_frame(body):
    if len(body) < 6:
        raise JpegError("short frame header")
    precision = body[0]
    height, width = struct.unpack(">HH", body[1:5])
    nc = body[5]
    if precision != 8:
        raise JpegError("%d-bit samples" % precision)
    if width == 0 or height == 0:
        raise JpegError("missing dimensions")
    if nc not in (1, 3):
        raise JpegError("%d colour components (CMYK?)" % nc)
    if len(body) < 6 + 3 * nc:
        raise JpegError("short frame header")
    if nc == 3:
        if body[7] not in _LUMA_SAMPLING:
            raise JpegError("unsupported chroma subsampling")
        if body[10] != 0x11 or body[13] != 0x11:
            raise JpegError("unsupported chroma subsampling")
    return width, height, nc


def read_info(f):
    """Inspect the JPEG header of open binary file f. Returns JpegInfo or raises JpegError.

    Stops at the first SOS, so for Ultra HDR files only the primary (SDR)
    image is examined and the appended gain map is never reached.
    """
    r = _Reader(f)
    if f.read(2) != b"\xff\xd8":
        raise JpegError("not a JPEG")
    r.pos += 2
    orientation = 1
    seen_exif = False
    info = None
    while True:
        if r.byte() != 0xFF:
            raise JpegError("bad marker at offset %d" % (r.pos - 1))
        m = r.byte()
        while m == 0xFF:  # fill bytes
            m = r.byte()
        if m == 0x01 or 0xD0 <= m <= 0xD7:
            continue  # standalone markers carry no length
        if m in (0x00, 0xD8, 0xD9):
            raise JpegError("unexpected marker 0x%02X in header" % m)
        length = r.u16()
        if length < 2:
            raise JpegError("bad segment length")
        body_len = length - 2
        if m == 0xDA:
            if info is None:
                raise JpegError("image data before frame header")
            info.orientation = orientation
            return info
        if m in _UNSUPPORTED_SOF:
            raise JpegError(_UNSUPPORTED_SOF[m])
        if m in (0xC0, 0xC1):
            if info is not None:
                raise JpegError("multiple frame headers")
            w, h, nc = _check_frame(r.read(body_len))
            info = JpegInfo(w, h, 1, m, nc)
        elif m == 0xE1 and not seen_exif and body_len >= 6:
            head = r.read(6)
            if head == b"Exif\x00\x00":
                seen_exif = True
                orientation = exif_orientation(r.read(body_len - 6))
            else:  # e.g. XMP
                r.skip(body_len - 6)
        else:
            r.skip(body_len)


def has_end_marker(f, size):
    """True if an EOI marker appears near the end of the file.

    Catches files cut off mid-scan, which the header walk cannot see. Looks
    at a window rather than the last two bytes because some writers pad.
    """
    n = min(size, TAIL_SCAN_BYTES)
    f.seek(size - n)
    return b"\xff\xd9" in f.read(n)


def inspect(path):
    """Full check of a file on disk. Returns JpegInfo or raises JpegError (OSError passes)."""
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(0)
        info = read_info(f)
        if not has_end_marker(f, size):
            raise JpegError("truncated file")
        return info
