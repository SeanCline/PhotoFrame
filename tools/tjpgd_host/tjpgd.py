"""ctypes wrapper for the host build of CircuitPython's TJpgDec.

Build first with:  python tools/tjpgd_host/build.py
"""

import ctypes
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LIB_NAME = "tjpgd.dll" if sys.platform == "win32" else "libtjpgd.so"
LIB_PATH = os.path.join(HERE, LIB_NAME)

RESULTS = {0: "OK", 1: "INTR", 2: "INP", 3: "MEM1", 4: "MEM2", 5: "PAR", 6: "FMT1",
           7: "FMT2", 8: "FMT3"}

_lib = None


def available():
    return os.path.exists(LIB_PATH)


def _load():
    global _lib
    if _lib is None:
        _lib = ctypes.CDLL(LIB_PATH)
        _lib.tj_decode.restype = ctypes.c_int
        _lib.tj_decode.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_int,
                                   ctypes.c_void_p, ctypes.c_int, ctypes.c_int,
                                   ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
    return _lib


class DecodeError(Exception):
    def __init__(self, code):
        Exception.__init__(self, RESULTS.get(code, str(code)))
        self.code = code


def prepare(data):
    """What jpegio.open() checks. Returns (w, h) or raises DecodeError."""
    w, h = ctypes.c_int(), ctypes.c_int()
    r = _load().tj_decode(data, len(data), 0, None, 0, 0, ctypes.byref(w), ctypes.byref(h))
    if r:
        raise DecodeError(r)
    return w.value, h.value


def decode(data, scale=0):
    """Full decode. Returns (w, h, array of the scaled size) or raises DecodeError.

    Pixels are RGB565_SWAPPED, as jpegio delivers them: CircuitPython's
    TJpgDec byte-swaps its output."""
    w, h = prepare(data)
    ow, oh = w >> scale, h >> scale
    buf = (ctypes.c_uint16 * (ow * oh))()
    rw, rh = ctypes.c_int(), ctypes.c_int()
    r = _load().tj_decode(data, len(data), scale, buf, ow, oh, ctypes.byref(rw), ctypes.byref(rh))
    if r:
        raise DecodeError(r)
    return ow, oh, buf


def to_image(ow, oh, buf):
    """RGB565_SWAPPED buffer -> Pillow RGB image (for inspection)."""
    from PIL import Image
    raw = bytearray(ow * oh * 3)
    for i, p in enumerate(buf):
        p = ((p & 0xFF) << 8) | (p >> 8)
        raw[3 * i] = (p >> 11) << 3
        raw[3 * i + 1] = ((p >> 5) & 63) << 2
        raw[3 * i + 2] = (p & 31) << 3
    return Image.frombytes("RGB", (ow, oh), bytes(raw))
