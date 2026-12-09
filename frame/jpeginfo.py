"""JPEG header inspection: frame type, dimensions, EXIF orientation.

Walks markers from SOI to the first SOS without decoding anything, so it is
cheap enough to run on every photo before handing it to jpegio. Pure Python.

The accepted format is exactly what the on-device software decoder (TJpgDec,
behind jpegio) handles: 8-bit baseline Huffman (SOF0 only), 1 or 3
components, luma sampling 1x1, 2x1 or 2x2, chroma 1x1, 8-bit quantization
tables, and tables that fit its 3500-byte workspace.
"""

import struct


class JpegError(Exception):
    """The file is not a JPEG this frame can show. str(e) says why."""


class JpegInfo:
    def __init__(self, width, height, orientation, sof, components, trailer=0):
        self.width = width
        self.height = height
        self.orientation = orientation  # EXIF 1..8
        self.sof = sof  # always 0xC0
        self.components = components
        self.trailer = trailer  # bytes of motion-photo video after the image(s)


_UNSUPPORTED_SOF = {
    0xC1: "extended sequential JPEG",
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
XMP_ID = b"http://ns.adobe.com/xap/1.0/\x00"

# TJpgDec limits as built into CircuitPython's jpegio (lib/tjpgd, JD_SZBUF and
# TJPGD_WORKSPACE_SIZE in shared-module/jpegio/JpegDecoder.h).
TJPGD_SZBUF = 512
TJPGD_POOL = 3500
_TJPGD_SIZED_SEGMENTS = (0xC0, 0xC4, 0xDB, 0xDD, 0xDA)


class _Pool:
    """Mirror of TJpgDec's alloc_pool. Its 3500-byte workspace holds the
    stream buffer, tables and MCU buffers, and a file whose tables do not
    fit fails to decode on the device even though it is a valid JPEG."""

    def __init__(self, size):
        self.left = size

    def alloc(self, n):
        n = (n + 3) & ~3
        if n > self.left:
            raise JpegError("tables too large for the decoder's memory")
        self.left -= n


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


class _Frame:
    def __init__(self, body):
        if len(body) < 6:
            raise JpegError("short frame header")
        precision = body[0]
        self.height, self.width = struct.unpack(">HH", body[1:5])
        self.nc = body[5]
        if precision != 8:
            raise JpegError("%d-bit samples" % precision)
        if self.width == 0 or self.height == 0:
            raise JpegError("missing dimensions")
        if self.nc not in (1, 3):
            raise JpegError("%d colour components (CMYK?)" % self.nc)
        if len(body) < 6 + 3 * self.nc:
            raise JpegError("short frame header")
        self.qtid = []
        for i in range(self.nc):
            samp = body[7 + 3 * i]
            if i == 0:
                if samp not in _LUMA_SAMPLING:
                    raise JpegError("unsupported chroma subsampling")
                self.mcu_blocks = (samp >> 4) * (samp & 15)
            elif samp != 0x11:
                raise JpegError("unsupported chroma subsampling")
            q = body[8 + 3 * i]
            if q > 3:
                raise JpegError("bad quantization table id")
            self.qtid.append(q)


def _load_dqt(body, pool, qt):
    i = 0
    while i < len(body):
        if len(body) - i < 65:
            raise JpegError("bad quantization table")
        if body[i] & 0xF0:
            raise JpegError("16-bit quantization table")
        pool.alloc(64 * 4)
        qt[body[i] & 3] = True
        i += 65


def _load_dht(body, pool, huff):
    i = 0
    n = len(body)
    while i < n:
        if n - i < 17:
            raise JpegError("bad Huffman table")
        d = body[i]
        if d & 0xEE:
            raise JpegError("unsupported Huffman table id")
        cls, num = d >> 4, d & 15
        count = 0
        for k in range(16):
            count += body[i + 1 + k]
        pool.alloc(16)
        pool.alloc(count * 2)
        i += 17
        if n - i < count:
            raise JpegError("bad Huffman table")
        pool.alloc(count)
        if cls == 0:
            for k in range(count):
                if body[i + k] > 11:
                    raise JpegError("bad Huffman table")
        i += count
        huff.add(num * 2 + cls)


def _check_scan(body, frame, pool, qt, huff):
    if frame is None:
        raise JpegError("image data before frame header")
    if len(body) < 1 + 2 * frame.nc or body[0] != frame.nc:
        raise JpegError("scan does not match frame")
    for i in range(frame.nc):
        if body[2 + 2 * i] not in (0x00, 0x11):
            raise JpegError("unsupported Huffman table assignment")
        # TJpgDec uses table 0 for luma and table 1 for chroma, whatever the
        # scan header says, so both classes of that table must exist.
        n = 1 if i else 0
        if (n * 2) not in huff or (n * 2 + 1) not in huff:
            raise JpegError("missing Huffman table")
        if not qt[frame.qtid[i]]:
            raise JpegError("missing quantization table")
    nb = frame.mcu_blocks
    pool.alloc(max(nb * 64 * 2 + 64, 256))
    pool.alloc((nb + 2) * 64 * 2)


def _attr_int(text, key):
    i = text.find(key)
    if i < 0:
        return 0
    i += len(key)
    n = 0
    while i < len(text) and 48 <= text[i] <= 57:
        n = n * 10 + text[i] - 48
        i += 1
    return n


def motion_trailer(xmp):
    """Length of the video a Pixel motion photo appends after its image(s),
    from the photo's XMP; 0 if it is not one. Current phones list it as the
    MotionPhoto item of a Container directory; 2018-2020 phones used
    GCamera:MicroVideoOffset (bytes from the end of the file)."""
    i = xmp.find(b'Semantic="MotionPhoto"')
    if i >= 0:
        start = xmp.rfind(b"<", 0, i)
        end = xmp.find(b">", i)
        if start >= 0 and end > i:
            n = _attr_int(xmp[start:end], b'Length="')
            if n:
                return n
    return _attr_int(xmp, b'MicroVideoOffset="')


def read_info(f):
    """Inspect the JPEG header of open binary file f. Returns JpegInfo or raises JpegError.

    Parses segments the way TJpgDec's jd_prepare does, so a file accepted
    here is one the device's decoder will start on. Stops at the first SOS,
    so for Ultra HDR files only the primary (SDR) image is examined and the
    appended gain map is never reached.
    """
    if f.read(2) != b"\xff\xd8":
        raise JpegError("not a JPEG")
    r = _Reader(f)
    pool = _Pool(TJPGD_POOL)
    pool.alloc(TJPGD_SZBUF)
    qt = [False, False, False, False]
    huff = set()
    frame = None
    orientation = 1
    seen_exif = False
    trailer = 0
    while True:
        # TJpgDec reads every marker as FF xx plus a length, with no special
        # case for fill bytes or standalone markers; doing the same keeps
        # this check from accepting files the decoder would misparse.
        head = r.read(4)
        if head[0] != 0xFF:
            raise JpegError("bad marker at offset %d" % (r.pos - 4))
        m = head[1]
        length = (head[2] << 8) | head[3]
        if length <= 2:
            raise JpegError("bad segment length")
        body_len = length - 2
        if m in _TJPGD_SIZED_SEGMENTS and body_len > TJPGD_SZBUF:
            raise JpegError("header segment too large for the decoder")
        if m == 0xD9:
            raise JpegError("no image data")
        if m in _UNSUPPORTED_SOF:
            raise JpegError(_UNSUPPORTED_SOF[m])
        if m == 0xC0:
            if frame is not None:
                raise JpegError("multiple frame headers")
            frame = _Frame(r.read(body_len))
        elif m == 0xC4:
            _load_dht(r.read(body_len), pool, huff)
        elif m == 0xDB:
            _load_dqt(r.read(body_len), pool, qt)
        elif m == 0xDA:
            _check_scan(r.read(body_len), frame, pool, qt, huff)
            return JpegInfo(frame.width, frame.height, orientation, 0xC0, frame.nc, trailer)
        elif m == 0xE1 and body_len >= 6:
            head = r.read(6)
            if head == b"Exif\x00\x00" and not seen_exif:
                seen_exif = True
                orientation = exif_orientation(r.read(body_len - 6))
            elif head == XMP_ID[:6] and body_len > len(XMP_ID) and not trailer:
                body = head + r.read(body_len - 6)
                if body[:len(XMP_ID)] == XMP_ID:
                    trailer = motion_trailer(body[len(XMP_ID):])
            else:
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
        # A motion photo ends with its video, so look for the image's end
        # just before that. The plain check stays as a fallback in case the
        # metadata is off.
        t = info.trailer
        if not ((0 < t < size and has_end_marker(f, size - t)) or has_end_marker(f, size)):
            raise JpegError("truncated file")
        return info
