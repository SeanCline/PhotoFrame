import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import initseq  # noqa: E402

from frame import panels  # noqa: E402

YAML = """
display:
  - platform: mipi_dsi
    init_sequence:
      - [0xE0, 0x00]
      - [0xE1, 0x93]
      - [0xE0, 0x02]
      - [0x29, 0x1F]   # a page-2 register, not DISPON
      - [0x11, 0x05]   # likewise not SLPOUT
      - [0xE0, 0x00]
      - [0x11, 0x00]
      - delay 120ms
      - [0x29, 0x00]
      - delay 20ms
touchscreen:
  - init_sequence:
      - [0x99, 0x99]
"""


def test_yaml_parse_reads_only_display_block():
    cmds = initseq.parse(YAML, yaml=True)
    assert cmds[0] == (0xE0, b"\x00", 0)
    assert (0x11, b"\x00", 120) in cmds and (0x29, b"\x00", 20) in cmds
    assert all(c[0] != 0x99 for c in cmds)


def test_finish_is_page_aware():
    out = initseq.finish(initseq.parse(YAML, yaml=True))
    assert (0x29, b"\x1f", 0) in out and (0x11, b"\x05", 0) in out  # page 2 kept
    assert (0x29, b"\x00", 20) not in out  # page-0 DISPON dropped
    assert out[-3:] == [(0x3A, b"\x55", 0), (0x36, b"\x00", 0), (0x11, b"\x00", 120)]


def test_finish_returns_to_page_0_before_dcs():
    out = initseq.finish([(0xE0, b"\x00", 0), (0xE0, b"\x04", 0), (0x2C, b"\x6b", 0)])
    assert out[-4:] == [(0xE0, b"\x00", 0), (0x3A, b"\x55", 0), (0x36, b"\x00", 0),
                        (0x11, b"", 120)]


@pytest.mark.parametrize("text", [
    "REGW 0xE0,0x00\nREGW 0xE1,0x93\nDELAY 120\n",
    "{0xE0,1,{0x00}},\n{0xE1,1,{0x93}},\nDelay(120);\n",
    "(0xE0, 0x00),\n(0xE1, 0x93),\ndelay(120),\n",
])
def test_vendor_and_esphome_text_forms(text):
    assert initseq.parse(text) == [(0xE0, b"\x00", 0), (0xE1, b"\x93", 120)]


def test_long_delay_split_and_roundtrip():
    cmds = [(0x11, b"", 600), (0x3A, b"\x55", 0)]
    data = initseq.to_bytes(cmds)
    assert 255 not in data[2:3]  # 255 would mean 500 ms to mipidsi
    decoded = initseq.decode(data)
    assert sum(c[2] for c in decoded) == 600
    assert decoded[-1] == (0x3A, b"\x55", 0)


@pytest.mark.parametrize("rev", ["v1", "v2"])
def test_generated_panels_are_complete(rev):
    p = panels.PANELS[rev]
    cmds = initseq.decode(p["init_sequence"])
    assert cmds[0] == (0xE0, b"\x00", 0)
    page0 = [c for page, c in initseq._pages(cmds) if page == 0]
    assert not any(c[0] == 0x29 for c in page0)
    assert (0x3A, b"\x55", 0) in page0
    assert page0[-1][0] == 0x11 and page0[-1][2] >= 120
    assert p["pixel_clock_hz"] * 16 // 2 <= p["lane_mbps"] * 1000000


@pytest.mark.parametrize("panel, board_id, want", [
    ("auto", "guition_jc8012p4a1", "v1"),
    ("auto", "guition_jc8012p4a1_rev3", "v2"),
    ("v2", "guition_jc8012p4a1", "v2"),
    ("v1", "guition_jc8012p4a1_rev3", "v1"),
])
def test_auto_panel_follows_the_firmware_build(panel, board_id, want):
    assert panels.resolve(panel, board_id) == want
