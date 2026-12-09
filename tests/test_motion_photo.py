"""Pixel motion photos: a JPEG (plus Ultra HDR gain map) with an MP4 appended."""

import os
import struct

import pytest

from frame import jpeginfo
from jpegs import pillow_jpeg
from tools.tjpgd_host import tjpgd

# Layout as Pixel phones write it (Motion Photo format 1.0).
XMP_CONTAINER = """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF
 xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:GCamera="http://ns.google.com/photos/1.0/camera/"
 xmlns:Container="http://ns.google.com/photos/1.0/container/"
 xmlns:Item="http://ns.google.com/photos/1.0/container/item/"
 GCamera:MotionPhoto="1" GCamera:MotionPhotoVersion="1"
 GCamera:MotionPhotoPresentationTimestampUs="968644">
<Container:Directory><rdf:Seq>
<rdf:li rdf:parseType="Resource"><Container:Item Item:Mime="image/jpeg" Item:Semantic="Primary"
 Item:Length="0" Item:Padding="0"/></rdf:li>
<rdf:li rdf:parseType="Resource"><Container:Item Item:Mime="image/jpeg" Item:Semantic="GainMap"
 Item:Length="{gain}"/></rdf:li>
<rdf:li rdf:parseType="Resource"><Container:Item Item:Mime="video/mp4" Item:Semantic="MotionPhoto"
 Item:Length="{video}" Item:Padding="0"/></rdf:li>
</rdf:Seq></Container:Directory></rdf:Description></rdf:RDF></x:xmpmeta>"""

XMP_MICROVIDEO = """<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF
 xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about=""
 xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" GCamera:MicroVideo="1"
 GCamera:MicroVideoVersion="1" GCamera:MicroVideoOffset="{video}"
 GCamera:MicroVideoPresentationTimestampUs="1000000"/></rdf:RDF></x:xmpmeta>"""


def fake_mp4(n):
    body = os.urandom(n - 24).replace(b"\xff\xd9", b"\x00\x00")
    return struct.pack(">I", 24) + b"ftypmp42" + bytes(12) + body


def with_xmp(jpeg, xmp):
    payload = jpeginfo.XMP_ID + xmp.encode()
    return jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload + jpeg[2:]


def motion_photo(fmt="container", video_len=200000, gain=True):
    gain_map = pillow_jpeg(200, 150) if gain else b""
    video = fake_mp4(video_len)
    xmp = (XMP_CONTAINER if fmt == "container" else XMP_MICROVIDEO).format(
        gain=len(gain_map), video=len(video))
    return with_xmp(pillow_jpeg(800, 600), xmp) + gain_map + video


def save(tmp_path, data, name="m.jpg"):
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


@pytest.mark.parametrize("fmt", ["container", "microvideo"])
@pytest.mark.parametrize("gain", [True, False])
def test_motion_photo_accepted_as_still(tmp_path, fmt, gain):
    info = jpeginfo.inspect(save(tmp_path, motion_photo(fmt, gain=gain)))
    assert (info.width, info.height) == (800, 600)
    assert info.trailer == 200000


def test_truncated_motion_photo_rejected(tmp_path):
    data = motion_photo(gain=False)
    image_end = len(data) - 200000
    cut = data[:image_end - 5000] + data[image_end:]  # image data missing, video intact
    with pytest.raises(jpeginfo.JpegError, match="truncated"):
        jpeginfo.inspect(save(tmp_path, cut))


def test_trailing_video_without_metadata_still_rejected(tmp_path):
    with pytest.raises(jpeginfo.JpegError, match="truncated"):
        jpeginfo.inspect(save(tmp_path, pillow_jpeg() + fake_mp4(50000)))


def test_wrong_length_in_metadata_falls_back(tmp_path):
    data = with_xmp(pillow_jpeg(), XMP_MICROVIDEO.format(video=999999999))
    assert jpeginfo.inspect(save(tmp_path, data)).trailer == 999999999


def test_motion_trailer_parsing():
    assert jpeginfo.motion_trailer(XMP_CONTAINER.format(gain=5, video=1234).encode()) == 1234
    assert jpeginfo.motion_trailer(XMP_MICROVIDEO.format(video=77).encode()) == 77
    assert jpeginfo.motion_trailer(b"<x:xmpmeta/>") == 0


@pytest.mark.skipif(not tjpgd.available(), reason="host TJpgDec not built")
def test_device_decoder_ignores_the_video():
    ow, oh, _ = tjpgd.decode(motion_photo(), 0)
    assert (ow, oh) == (800, 600)
