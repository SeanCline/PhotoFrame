"""jpeginfo must accept exactly what the device's decoder accepts.

Uses a host build of CircuitPython's own TJpgDec (tools/tjpgd_host). Skipped
when the library has not been built: python tools/tjpgd_host/build.py
"""

import io
import os
import sys

import pytest
from PIL import Image

from frame import geometry
from frame.jpeginfo import JpegError, read_info
from jpegs import (EOI, STANDARD_TABLES, dht, dqt, exif_app1, pillow_jpeg, raw_jpeg, segment,
                   sof, sos)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools", "tjpgd_host"))
import tjpgd  # noqa: E402

pytestmark = pytest.mark.skipif(not tjpgd.available(), reason="host TJpgDec not built")


def photo_like(w, h, seed=0):
    # Smooth gradients plus mild noise compress like a real photo, unlike
    # pure noise, and keep the files small enough for fast tests.
    base = Image.linear_gradient("L").resize((w, h))
    noise = Image.effect_noise((w, h), 25)
    return Image.merge("RGB", (base, noise, base.transpose(Image.Transpose.FLIP_LEFT_RIGHT)))


def save(img, **kw):
    buf = io.BytesIO()
    img.save(buf, "JPEG", **kw)
    return buf.getvalue()


def three_qtables(sub):
    img = photo_like(64, 48)
    q = [list(range(1, 65))] * 3
    return save(img, qtables=q, subsampling=sub)


CASES = {
    "baseline-420": pillow_jpeg(64, 48),
    "baseline-422": pillow_jpeg(64, 48, subsampling=1),
    "baseline-444": pillow_jpeg(64, 48, subsampling=0),
    "grey": pillow_jpeg(mode="L"),
    "optimized-huffman": pillow_jpeg(optimize=True),
    "progressive": pillow_jpeg(progressive=True),
    "cmyk": pillow_jpeg(mode="CMYK"),
    "exif-6": pillow_jpeg(orientation=6),
    "q100": pillow_jpeg(quality=100),
    "three-qtables-420": three_qtables(2),
    "three-qtables-444": three_qtables(0),
    "ultra-hdr-style": pillow_jpeg(orientation=8) + pillow_jpeg(mode="L"),
    "raw-standard": raw_jpeg(sof()),
    "raw-sof1": raw_jpeg(sof(0xC1)),
    "raw-no-tables": raw_jpeg(sof(), tables=()),
    "raw-16bit-dqt": raw_jpeg(sof(), tables=(dqt(0, 1, precision=1), STANDARD_TABLES[1])),
    "raw-table-id-2": raw_jpeg(sof(), tables=(dqt(0, 1), dht(0x00, 0x10, 0x02, 0x12))),
    "raw-fill-bytes": raw_jpeg(b"\xff" + sof()),
    "raw-rst-in-header": raw_jpeg(b"\xff\xd0" + sof()),
    "raw-bad-sos-tables": b"\xff\xd8" + b"".join(STANDARD_TABLES) + sof() + sos((0, 1, 0x11)) + EOI,
    "raw-exif-then-xmp": raw_jpeg(exif_app1(3), segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00x"),
                                  sof()),
    "heic": b"\x00\x00\x00\x18ftypheic" + bytes(64),
    "text": b"not a jpeg at all\n" * 4,
}


def tjpgd_ok(data):
    try:
        tjpgd.prepare(data)
        return True
    except tjpgd.DecodeError:
        return False


def jpeginfo_ok(data):
    try:
        read_info(io.BytesIO(data))
        return True
    except JpegError:
        return False


@pytest.mark.parametrize("name", sorted(CASES))
def test_agrees_with_tjpgd(name):
    data = CASES[name]
    assert jpeginfo_ok(data) == tjpgd_ok(data)


def test_three_qtables_420_is_the_pool_limit():
    # Documents the real-world risk: such files are valid but undecodable.
    assert not tjpgd_ok(CASES["three-qtables-420"])
    assert tjpgd_ok(CASES["three-qtables-444"])


@pytest.mark.parametrize("w,h", [(640, 480), (601, 449), (17, 9)])
@pytest.mark.parametrize("scale", [0, 1, 2, 3])
def test_decoded_size_matches_geometry(w, h, scale):
    # geometry.shifted() predicts the size of the scaled decode.
    ow, oh, buf = tjpgd.decode(pillow_jpeg(w, h), scale)
    seen_w = max(i % ow for i, p in enumerate(buf) if p) + 1
    seen_h = max(i // ow for i, p in enumerate(buf) if p) + 1
    assert (seen_w, seen_h) == (geometry.shifted(w, scale), geometry.shifted(h, scale))


def test_scaled_decode_looks_like_the_photo():
    img = photo_like(512, 384)
    data = save(img, quality=90)
    ow, oh, buf = tjpgd.decode(data, 1)
    got = tjpgd.to_image(ow, oh, buf)
    want = img.resize((ow, oh), Image.Resampling.BOX)
    diff = sum(abs(a - b) for pa, pb in zip(got.get_flattened_data(), want.get_flattened_data()) for a, b in zip(pa, pb))
    assert diff / (ow * oh * 3) < 12


CORPUS = os.path.join(os.path.dirname(__file__), "corpus")


def corpus_files():
    out = []
    for sub in ("ok", "bad"):
        d = os.path.join(CORPUS, sub)
        if os.path.isdir(d):
            out += [os.path.join(d, n) for n in sorted(os.listdir(d)) if not n.startswith(".")]
    return out


@pytest.mark.parametrize("path", corpus_files())
def test_corpus_agrees_with_tjpgd(path):
    with open(path, "rb") as f:
        data = f.read()
    assert jpeginfo_ok(data) == tjpgd_ok(data)
