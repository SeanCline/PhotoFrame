"""Draw STL files to a PNG without a GPU (OpenSCAD's own PNG export needs
OpenGL). Flat shading with a depth buffer; good enough to check a design.

  python tools/stlview.py out.png AZ EL a.stl:#c8a26e b.stl:#555 ...
AZ/EL in degrees: azimuth around Z (0 = looking along +Y), elevation.
"""

import math
import sys

import numpy as np
from PIL import Image


def load(path):
    data = open(path, "rb").read()
    if data[:5] == b"solid" and b"facet" in data[:300]:
        v = [list(map(float, line.split()[1:4])) for line in data.decode().splitlines()
             if line.strip().startswith("vertex")]
        return np.array(v).reshape(-1, 3, 3)
    n = int.from_bytes(data[80:84], "little")
    rec = np.frombuffer(data[84:84 + n * 50], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    return rec["v"].astype(float)


def render(out, az, el, items, size=(1400, 1000), ortho=True):
    a, e = math.radians(az), math.radians(el)
    # camera looks along d; right r and up u
    d = np.array([math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), -math.sin(e)])
    r = np.array([math.cos(a), -math.sin(a), 0.0])
    u = np.cross(r, d)
    light = -d + 0.6 * u + 0.3 * r
    light /= np.linalg.norm(light)
    tris, cols = [], []
    for path, color in items:
        t = load(path)
        tris.append(t)
        rgb = np.array(Image.new("RGB", (1, 1), color).getpixel((0, 0)), dtype=float)
        cols.append(np.repeat(rgb[None], len(t), 0))
    T = np.concatenate(tris)
    C = np.concatenate(cols)
    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    keep = ln > 1e-9
    T, C, nrm = T[keep], C[keep], nrm[keep] / ln[keep, None]
    facing = nrm @ -d
    shade = np.clip(np.abs(nrm @ light), 0, 1) * 0.75 + 0.25
    P = np.stack([T @ r, T @ u], axis=-1)
    Z = T @ d
    lo, hi = P.reshape(-1, 2).min(0), P.reshape(-1, 2).max(0)
    scale = 0.92 * min(size[0] / (hi[0] - lo[0]), size[1] / (hi[1] - lo[1]))
    mid = (lo + hi) / 2
    S = (P - mid) * scale * np.array([1, -1]) + np.array(size) / 2
    w, h = size
    zbuf = np.full((h, w), np.inf)
    img = np.full((h, w, 3), 245, dtype=np.uint8)
    for i in range(len(S)):
        (x0, y0), (x1, y1), (x2, y2) = S[i]
        den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(den) < 1e-12:
            continue
        bx0, bx1 = max(int(min(x0, x1, x2)), 0), min(int(max(x0, x1, x2)) + 1, w)
        by0, by1 = max(int(min(y0, y1, y2)), 0), min(int(max(y0, y1, y2)) + 1, h)
        if bx0 >= bx1 or by0 >= by1:
            continue
        xs, ys = np.meshgrid(np.arange(bx0, bx1) + 0.5, np.arange(by0, by1) + 0.5)
        l0 = ((y1 - y2) * (xs - x2) + (x2 - x1) * (ys - y2)) / den
        l1 = ((y2 - y0) * (xs - x2) + (x0 - x2) * (ys - y2)) / den
        l2 = 1 - l0 - l1
        inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        z = l0 * Z[i, 0] + l1 * Z[i, 1] + l2 * Z[i, 2]
        region = zbuf[by0:by1, bx0:bx1]
        upd = inside & (z < region)
        region[upd] = z[upd]
        c = C[i] * shade[i] * (1.0 if facing[i] > 0 else 0.8)
        img[by0:by1, bx0:bx1][upd] = c.astype(np.uint8)
    img = Image.fromarray(img)
    img.save(out)


if __name__ == "__main__":
    out, az, el = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    items = [tuple(a.rsplit(":", 1)) if ":" in a[2:] else (a, "#999999") for a in sys.argv[4:]]
    render(out, az, el, items)
