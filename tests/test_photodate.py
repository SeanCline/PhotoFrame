import glob
import io
import os
import random
import struct

import pytest
from PIL import Image

from frame import photodate
from jpegs import pillow_jpeg, segment

CORPUS = sorted(glob.glob(os.path.join(os.path.dirname(__file__), "corpus", "ok", "*.jpg")))


def tiff(e="<", pad=0, **tags):
    """IFD0 with DateTime and an EXIF directory; pad moves the dates further in."""
    top = [(0x0132, tags["changed"])] if "changed" in tags else []
    sub = [(t, tags[k]) for k, t in (("taken", 0x9003), ("digitized", 0x9004)) if k in tags]
    sub_at = 8 + 2 + 12 * (len(top) + 1) + 4
    text_at = sub_at + 2 + 12 * len(sub) + 4 + pad
    texts = b""

    def entry(tag, text):
        nonlocal texts
        out = struct.pack(e + "HHII", tag, 2, 20, text_at + len(texts))
        texts += text.encode() + b"\x00"
        return out

    ifd0 = struct.pack(e + "H", len(top) + 1) + b"".join(entry(*t) for t in top)
    ifd0 += struct.pack(e + "HHII", 0x8769, 4, 1, sub_at) + bytes(4)
    exif = struct.pack(e + "H", len(sub)) + b"".join(entry(*t) for t in sub) + bytes(4)
    head = (b"II" if e == "<" else b"MM") + struct.pack(e + "HI", 42, 8)
    return head + ifd0 + exif + bytes(pad) + texts


def jpeg(block):
    data = pillow_jpeg()
    return data[:2] + segment(0xE0, b"JFIF\x00" + bytes(9)) + segment(0xE1, b"Exif\x00\x00" + block) + data[2:]


@pytest.mark.parametrize("e", ["<", ">"])
@pytest.mark.parametrize("pad", [0, 5000, 40000])
def test_exif_dates(e, pad):
    block = tiff(e, pad, taken="2024:03:05 14:22:11", changed="2025:01:02 03:04:05")
    assert photodate.read_exif_dates(io.BytesIO(jpeg(block))) == ("20240305142211", "20250102030405")


def test_digitized_is_used_without_taken():
    f = io.BytesIO(jpeg(tiff(digitized="2024:03:05 14:22:11")))
    assert photodate.read_exif_dates(f) == ("20240305142211", None)


@pytest.mark.parametrize("text", ["0000:00:00 00:00:00", "    :  :     :  :  ", "2024:13:05 14:22:11",
                                  "not a date at all!!"])
def test_blank_or_bad_date_is_none(text):
    assert photodate.read_exif_dates(io.BytesIO(jpeg(tiff(taken=text)))) == (None, None)


def test_no_exif():
    assert photodate.read_exif_dates(io.BytesIO(pillow_jpeg())) == (None, None)
    assert photodate.read_exif_dates(io.BytesIO(b"")) == (None, None)
    assert photodate.read_exif_dates(io.BytesIO(b"\xff\xd8\xff\xe1\x00\x00" + bytes(20))) == (None, None)


def test_damaged_exif_never_raises():
    rng = random.Random(4)
    good = jpeg(tiff(taken="2024:03:05 14:22:11", changed="2025:01:02 03:04:05"))
    for _ in range(5000):
        bad = bytearray(good[:rng.randrange(200)] if rng.random() < 0.3 else good)
        for _ in range(rng.randrange(1, 6)):
            if bad:
                bad[rng.randrange(min(len(bad), 180))] = rng.randrange(256)
        photodate.read_exif_dates(io.BytesIO(bytes(bad)))


@pytest.mark.skipif(not CORPUS, reason="no sample photos")
def test_real_photos_match_pillow():
    for path in CORPUS:
        want = Image.open(path).getexif().get_ifd(0x8769)[0x9003]
        got, source = photodate.read(path, "x.jpg")
        assert source == "photo" and got == want.replace(":", "").replace(" ", "")


@pytest.mark.parametrize("name,want", [
    ("PXL_20260307_161103123.jpg", "20260307161103"),
    ("PXL_20260307_161103123.PORTRAIT-01.COVER.jpg", "20260307161103"),
    ("20240305_142211.jpg", "20240305142211"),
    ("IMG20240305142211.jpg", "20240305142211"),
    ("IMG-20240305-WA0001.jpg", "20240305000000"),
    ("2024-03-05 14.22.11.jpg", "20240305142211"),
    ("Screenshot_2024-03-05-14-22-11.jpg", "20240305142211"),
    ("20240305_1.jpg", "20240305000000"),
    ("20240305_999999.jpg", "20240305000000"),
    ("IMG_1234.jpg", None),
    ("1709648531123.jpg", None),
    ("12345678.jpg", None),
    ("2024-99-05.jpg", None),
    ("beach 2024.jpg", None),
])
def test_from_name(name, want):
    assert photodate.from_name(name) == want


def test_source_order(tmp_path):
    p = tmp_path / "x.jpg"
    named = "20230101_000000.jpg"

    def read(block, name):
        p.write_bytes(jpeg(block) if block else pillow_jpeg())
        os.utime(p, (1000000000, 1000000000))  # 2001-09-09 01:46:40 UTC
        return photodate.read(str(p), name)

    taken, changed = "2024:03:05 14:22:11", "2025:01:02 03:04:05"
    assert read(tiff(taken=taken, changed=changed), named) == ("20240305142211", "photo")
    assert read(tiff(changed=changed), named) == ("20230101000000", "name")
    assert read(tiff(changed=changed), "x.jpg") == ("20250102030405", "file")
    assert read(None, "x.jpg") == ("20010909014640", "file")
