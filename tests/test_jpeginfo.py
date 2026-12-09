import io
import os

import pytest

from frame import jpeginfo
from frame.jpeginfo import JpegError, exif_orientation, read_info
from jpegs import (EOI, STANDARD_TABLES, dht, dqt, exif_app1, pillow_jpeg, raw_jpeg,
                   segment, sof, sos)


def info(data):
    return read_info(io.BytesIO(data))


def inspect_bytes(tmp_path, data, name="x.jpg"):
    p = tmp_path / name
    p.write_bytes(data)
    return jpeginfo.inspect(str(p))


def test_baseline_dimensions():
    i = info(pillow_jpeg(640, 480))
    assert (i.width, i.height, i.orientation, i.sof, i.components) == (640, 480, 1, 0xC0, 3)


@pytest.mark.parametrize("o", range(1, 9))
def test_exif_orientations_from_pillow(o):
    assert info(pillow_jpeg(orientation=o)).orientation == o


@pytest.mark.parametrize("endian", ["<", ">"])
def test_exif_both_byte_orders(endian):
    assert info(raw_jpeg(exif_app1(6, endian), sof())).orientation == 6


def test_orientation_tag_after_other_tags():
    other = [(0x010F, 3, 1, 0), (0x0110, 3, 1, 0)]
    assert info(raw_jpeg(exif_app1(8, extra_entries=other), sof())).orientation == 8


@pytest.mark.parametrize("tiff", [
    b"", b"XX*\x00\x08\x00\x00\x00", b"MM\x00\x2b\x00\x00\x00\x08",
    b"MM\x00\x2a\xff\xff\xff\xff",  # IFD offset past end
    b"MM\x00\x2a\x00\x00\x00\x08\x00\x05",  # entry count past end
])
def test_malformed_exif_defaults_to_1(tiff):
    assert exif_orientation(tiff) == 1


def test_out_of_range_or_wrong_type_orientation_is_1():
    assert info(raw_jpeg(exif_app1(9), sof())).orientation == 1
    assert info(raw_jpeg(exif_app1(6, typ=4), sof())).orientation == 1


def test_xmp_app1_is_skipped_and_exif_still_found():
    xmp = segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x/>")
    assert info(raw_jpeg(xmp, exif_app1(3), sof())).orientation == 3


def test_fill_bytes_rejected_like_tjpgd():
    # Legal JPEG, but TJpgDec reads FF FF as a marker and misparses the rest.
    data = raw_jpeg(b"\xff" + sof())
    with pytest.raises(JpegError):
        info(data)


@pytest.mark.parametrize("sub", [0, 1, 2])  # 4:4:4, 4:2:2, 4:2:0
def test_supported_subsampling(sub):
    assert info(pillow_jpeg(64, 64, subsampling=sub)).width == 64


def test_grayscale_ok():
    assert info(pillow_jpeg(mode="L")).components == 1


def test_raw_baseline_with_standard_tables_ok():
    assert info(raw_jpeg(sof())).sof == 0xC0


def test_standard_tables_two_qtables_fit_pool_for_420():
    # About 3476 of TJpgDec's 3500 bytes: the common camera case just fits.
    assert info(raw_jpeg(sof())).width == 100


def test_three_qtables_overflow_pool_for_420():
    comps = ((1, 0x22, 0), (2, 0x11, 1), (3, 0x11, 2))
    data = raw_jpeg(sof3(comps), tables=(dqt(0, 1, 2), STANDARD_TABLES[1]))
    with pytest.raises(JpegError, match="memory"):
        info(data)


def test_three_qtables_fit_for_444():
    comps = ((1, 0x11, 0), (2, 0x11, 1), (3, 0x11, 2))
    data = raw_jpeg(sof3(comps), tables=(dqt(0, 1, 2), STANDARD_TABLES[1]))
    assert info(data).width == 100


def sof3(comps):
    import struct
    body = bytes([8]) + struct.pack(">HHB", 80, 100, 3)
    for cid, samp, q in comps:
        body += bytes([cid, samp, q])
    return segment(0xC0, body)


@pytest.mark.parametrize("data,reason", [
    (pillow_jpeg(progressive=True), "progressive"),
    (pillow_jpeg(mode="CMYK"), "CMYK"),
    (raw_jpeg(sof(0xC9)), "arithmetic"),
    (raw_jpeg(sof(0xC1)), "extended sequential"),
    (raw_jpeg(sof(), tables=()), "missing Huffman"),
    (raw_jpeg(sof(), tables=(STANDARD_TABLES[1],)), "missing quantization"),
    (raw_jpeg(sof(), tables=(dqt(0, 1, precision=1), STANDARD_TABLES[1])), "16-bit"),
    (raw_jpeg(sof(), tables=(dqt(0, 1), dht(0x00, 0x10, 0x02, 0x12))), "table id"),
    (raw_jpeg(sof(), tables=(dqt(0, 1), segment(0xC4, b"\x00" * 600))), "too large"),
    (b"\xff\xd8" + b"".join(STANDARD_TABLES) + sof() + sos((0x00, 0x01, 0x11)) + EOI,
     "table assignment"),
    (raw_jpeg(sof(0xC3)), "lossless"),
    (raw_jpeg(sof(precision=12)), "12-bit"),
    (raw_jpeg(sof(w=0)), "dimensions"),
    (raw_jpeg(sof(comps=((1, 0x12), (2, 0x11), (3, 0x11)))), "subsampling"),
    (raw_jpeg(sof(comps=((1, 0x22), (2, 0x21), (3, 0x11)))), "subsampling"),
    (raw_jpeg(sof(), sof()), "multiple"),
    (raw_jpeg(), "before frame header"),
    (raw_jpeg(b"\xff\xd0" + sof()), "truncated"),  # RST read as a segment, as TJpgDec does
    (b"\xff\xd8\xff\xd9", "truncated"),
    (b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64, "not a JPEG"),
    (b"hello, I am a text file\n", "not a JPEG"),
    (b"", "not a JPEG"),
    (pillow_jpeg()[:20], "truncated header"),
    (b"\xff\xd8\x12\x34\x00\x10", "bad marker"),
    (b"\xff\xd8\xff\xc0\x00\x01", "segment length"),
])
def test_rejections(data, reason):
    with pytest.raises(JpegError, match=reason):
        info(data)


def test_ultra_hdr_style_appended_gain_map(tmp_path):
    primary = pillow_jpeg(400, 300, orientation=6)
    gain_map = pillow_jpeg(100, 75, mode="L")
    i = inspect_bytes(tmp_path, primary + gain_map)
    assert (i.width, i.height, i.orientation) == (400, 300, 6)


def test_inspect_accepts_whole_file(tmp_path):
    assert inspect_bytes(tmp_path, pillow_jpeg(320, 240)).width == 320


def test_inspect_rejects_file_truncated_in_scan(tmp_path):
    big = pillow_jpeg(800, 600, quality=95)
    with pytest.raises(JpegError, match="truncated file"):
        inspect_bytes(tmp_path, big[: len(big) * 2 // 3])


def test_inspect_allows_trailing_padding(tmp_path):
    assert inspect_bytes(tmp_path, pillow_jpeg() + b"\x00" * 100).width == 64


def test_inspect_missing_file_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        jpeginfo.inspect(str(tmp_path / "nope.jpg"))


# Real photos: drop files into tests/corpus/ok (must pass) and
# tests/corpus/bad (must be rejected), e.g. Pixel 10 originals.
CORPUS = os.path.join(os.path.dirname(__file__), "corpus")


def _corpus(sub):
    d = os.path.join(CORPUS, sub)
    if not os.path.isdir(d):
        return []
    return [os.path.join(d, n) for n in sorted(os.listdir(d)) if not n.startswith(".")]


@pytest.mark.parametrize("path", _corpus("ok"))
def test_corpus_ok(path):
    i = jpeginfo.inspect(path)
    assert i.width > 0 and i.height > 0


@pytest.mark.parametrize("path", _corpus("bad"))
def test_corpus_bad(path):
    with pytest.raises(JpegError):
        jpeginfo.inspect(path)
