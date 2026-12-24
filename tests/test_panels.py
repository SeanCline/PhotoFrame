import pytest

from frame import panels


def decode(seq):
    """(page, command, params, delay_ms) for each entry, read the way mipidsi does."""
    i, page, out = 0, 0, []
    while i < len(seq):
        cmd, n = seq[i], seq[i + 1]
        delay, n = n & 0x80, n & 0x7F
        params = seq[i + 2:i + 2 + n]
        i += 2 + n
        out.append((page, cmd, params, seq[i] if delay else 0))
        i += 1 if delay else 0
        if cmd == 0xE0:  # JD9365: switches register pages
            page = params[0]
    assert i == len(seq)
    return out


@pytest.mark.parametrize("rev", ["v1", "v2"])
def test_panels_are_complete(rev):
    p = panels.PANELS[rev]
    # Only page 0 holds the standard commands; elsewhere the same numbers
    # are panel registers.
    page0 = [c[1:] for c in decode(p["init_sequence"]) if c[0] == 0]
    assert page0[0] == (0xE0, b"\x00", 0)
    assert not any(cmd == 0x29 for cmd, _, _ in page0)  # mipidsi turns the display on itself
    assert (0x3A, b"\x55", 0) in page0  # RGB565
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
