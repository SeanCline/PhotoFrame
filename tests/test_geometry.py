import math

import pytest

from frame import geometry as g

LAND = g.screen_size("landscape")
PORT = g.screen_size("portrait")


def test_screen_sizes():
    assert LAND == (1280, 800) and PORT == (800, 1280)


@pytest.mark.parametrize("o,turns,ang", [
    (1, 0, 0.0), (3, 2, math.pi), (6, 1, math.pi / 2), (8, 3, -math.pi / 2),
    (2, 0, 0.0), (4, 2, math.pi), (5, 3, -math.pi / 2), (7, 1, math.pi / 2),
    (0, 0, 0.0), (99, 0, 0.0),
])
def test_orientation_to_angle(o, turns, ang):
    assert g.quarter_turns(o) == turns
    assert g.angle(turns) == ang


def test_pixel_landscape_12mp_cover():
    p = g.plan(4080, 3072, 1, *LAND, "fit")
    assert p.mode == "cover" and p.shift == 1
    assert (p.decoded_w, p.decoded_h) == (2040, 1536)
    assert p.scale == pytest.approx(1280 / 2040)
    assert not p.needs_fill


def test_pixel_portrait_12mp_fit_decodes_smaller():
    # Stored landscape, EXIF 6: shown portrait and letterboxed. A quarter-scale
    # decode is 1020 px tall, still above the 800 px screen, so no upscaling.
    p = g.plan(4080, 3072, 6, *LAND, "fit")
    assert p.mode == "fit" and p.shift == 2 and p.turns == 1
    assert p.scale == pytest.approx(800 / 1020)
    assert p.needs_fill


def test_pixel_portrait_fill():
    p = g.plan(4080, 3072, 6, *LAND, "fill")
    assert p.mode == "cover" and p.shift == 1 and not p.needs_fill
    assert p.scale == pytest.approx(1280 / 1536)


def test_pixel_pro_50mp():
    p = g.plan(8160, 6144, 1, *LAND, "fit")
    assert p.shift == 2 and (p.decoded_w, p.decoded_h) == (2040, 1536)


def test_scale_never_exceeds_one_when_avoidable():
    for w, h, o in [(4080, 3072, 1), (4080, 3072, 6), (3072, 4080, 1), (8160, 6144, 8)]:
        for mm in ("fit", "fill"):
            p = g.plan(w, h, o, *LAND, mm)
            assert p.scale <= 1.0
            # and one more halving would have needed upscaling (or not fit)
            n = p.shift + 1
            if n <= g.MAX_DECODE_SHIFT:
                dw, dh = g.displayed(g.shifted(w, n), g.shifted(h, n), p.turns)
                assert g.render_scale(dw, dh, *LAND, p.mode) > 1.0


def test_small_image_upscaled_at_full_decode():
    p = g.plan(640, 480, 1, *LAND, "fit")
    assert p.shift == 0 and p.scale == pytest.approx(2.0)


def test_too_large_for_scratch_is_none():
    assert g.plan(20000, 15000, 1, *LAND, "fit") is None


def test_scratch_forces_larger_shift():
    p = g.plan(4096, 4096, 1, *LAND, "fit", scratch_w=1024, scratch_h=1024)
    assert p.shift == 2


def test_square_photo_uses_portrait_mode_setting():
    assert g.plan(3000, 3000, 1, *LAND, "fit").mode == "fit"
    assert g.plan(3000, 3000, 1, *LAND, "fill").mode == "cover"


def test_portrait_screen_mirrors_landscape():
    p = g.plan(3072, 4080, 1, *PORT, "fit")
    assert p.mode == "cover" and p.scale == pytest.approx(1280 / 2040)
    q = g.plan(4080, 3072, 1, *PORT, "fit")
    assert q.mode == "fit" and q.needs_fill


def test_placement_from_real_bitmap_size():
    p = g.placement(2039, 1535, 1, 0, *LAND, "cover")
    assert p.scale == pytest.approx(max(1280 / 2039, 800 / 1535))
    assert not p.needs_fill
