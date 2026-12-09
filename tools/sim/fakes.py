"""Desktop stand-ins for the three CircuitPython modules frame.render uses.

They follow the C implementations closely enough that the simulator shows
what the panel will show:
  jpegio      decodes with the host build of CircuitPython's own TJpgDec
              (tools/tjpgd_host), same scaling, cropping and RGB565_SWAPPED
  bitmaptools rotozoom ported from shared-module/bitmaptools/__init__.c:
              same bounding box, nearest-neighbour sampling, truncation and
              source clipping
  displayio   Bitmap over a numpy uint16 array
"""

import math
import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tjpgd_host"))
import tjpgd  # noqa: E402


class Bitmap:
    def __init__(self, width, height, value_count):
        self.width = width
        self.height = height
        self.a = np.zeros((height, width), dtype=np.uint16)

    def __getitem__(self, xy):
        x, y = xy
        return int(self.a[y, x])

    def __setitem__(self, xy, v):
        x, y = xy
        self.a[y, x] = v

    def fill(self, v):
        self.a[:] = v


displayio = types.SimpleNamespace(Bitmap=Bitmap)


def fill_region(dest, x1, y1, x2, y2, value):
    x1, x2 = sorted((x1, x2))
    y1, y2 = sorted((y1, y2))
    dest.a[max(0, y1):min(dest.height, y2), max(0, x1):min(dest.width, x2)] = value


def _trunc16(v):
    # C casts to int16_t truncate toward zero.
    return int(v)


def rotozoom(dest, source, *, ox=None, oy=None, dest_clip0=None, dest_clip1=None,
             px=None, py=None, source_clip0=None, source_clip1=None,
             angle=0.0, scale=1.0, skip_index=None):
    ox = dest.width // 2 if ox is None else ox
    oy = dest.height // 2 if oy is None else oy
    px = source.width // 2 if px is None else px
    py = source.height // 2 if py is None else py
    dc0x, dc0y = dest_clip0 or (0, 0)
    dc1x, dc1y = dest_clip1 or (dest.width, dest.height)
    sc0x, sc0y = source_clip0 or (0, 0)
    sc1x, sc1y = source_clip1 or (source.width, source.height)

    s, c = math.sin(angle), math.cos(angle)
    minx, miny, maxx, maxy = dc1x, dc1y, dc0x, dc0y
    corners = [(-px, -py), (source.width - px, -py), (-px, source.height - py),
               (source.width - px, source.height - py)]
    for cx, cy in corners:
        dx = c * cx * scale - s * cy * scale + ox
        dy = s * cx * scale + c * cy * scale + oy
        minx, maxx = min(minx, _trunc16(dx)), max(maxx, _trunc16(dx))
        miny, maxy = min(miny, _trunc16(dy)), max(maxy, _trunc16(dy))
    minx, miny = max(minx, dc0x), max(miny, dc0y)
    maxx, maxy = min(maxx, dc1x - 1), min(maxy, dc1y - 1)
    if minx > maxx or miny > maxy:
        return

    dv_col = c / scale
    du_col = s / scale
    du_row = dv_col
    dv_row = -du_col
    startu = px - (ox * dv_col + oy * du_col)
    startv = py - (ox * dv_row + oy * du_row)

    xs = np.arange(minx, maxx + 1, dtype=np.float64)
    ys = np.arange(miny, maxy + 1, dtype=np.float64)[:, None]
    u = startu + ys * du_col + xs * du_row
    v = startv + ys * dv_col + xs * dv_row
    inside = (u >= sc0x) & (u < sc1x) & (v >= sc0y) & (v < sc1y)
    ui = np.where(inside, u, 0).astype(np.int64)
    vi = np.where(inside, v, 0).astype(np.int64)
    pixels = source.a[vi, ui]
    if skip_index is not None:
        inside &= pixels != skip_index
    region = dest.a[miny:maxy + 1, minx:maxx + 1]
    region[inside] = pixels[inside]


bitmaptools = types.SimpleNamespace(fill_region=fill_region, rotozoom=rotozoom)


class JpegDecoder:
    def __init__(self, *, software_ok=True):
        self.data = None

    def open(self, src):
        if isinstance(src, str):
            with open(src, "rb") as f:
                self.data = f.read()
        else:
            self.data = bytes(src)
        try:
            return tjpgd.prepare(self.data)
        except tjpgd.DecodeError as e:
            raise RuntimeError(str(e))

    def decode(self, bitmap, scale=0, x=0, y=0, *, x1=0, y1=0, x2=None, y2=None,
               skip_source_index=None, skip_dest_index=None):
        if self.data is None:
            raise RuntimeError("decode() without open()")
        data, self.data = self.data, None
        try:
            ow, oh, buf = tjpgd.decode(data, scale)
        except tjpgd.DecodeError as e:
            raise RuntimeError(str(e))
        img = np.frombuffer(buf, dtype=np.uint16).reshape(oh, ow)
        x2 = ow if x2 is None else min(x2, ow)
        y2 = oh if y2 is None else min(y2, oh)
        part = img[y1:y2, x1:x2]
        h = min(part.shape[0], bitmap.height - y)
        w = min(part.shape[1], bitmap.width - x)
        bitmap.a[y:y + h, x:x + w] = part[:h, :w]


jpegio = types.SimpleNamespace(JpegDecoder=JpegDecoder)


def to_rgb(bitmap):
    """RGB565_SWAPPED bitmap -> HxWx3 uint8 array."""
    p = bitmap.a.byteswap()
    r = ((p >> 11) & 31).astype(np.uint8) << 3
    g = ((p >> 5) & 63).astype(np.uint8) << 2
    b = (p & 31).astype(np.uint8) << 3
    return np.dstack([r | (r >> 5), g | (g >> 6), b | (b >> 5)])
