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


def test_too_large_for_scratch_is_none_in_fit_mode():
    # Portrait on a landscape screen: fit mode needs the whole image.
    assert g.plan(18000, 20000, 1, *LAND, "fit") is None


def test_cover_crops_instead_of_giving_up():
    # Too wide for scratch at every usable shift; cover shows only the middle.
    p = g.plan(30000, 3000, 1, *LAND, "fit")
    assert p.mode == "cover" and p.shift == 2
    assert p.decoded_w <= 2048 and p.decoded_h == 750
    x1, y1, x2, y2 = p.crop
    assert (x1 + x2) / 2 == pytest.approx(7500 / 2, abs=1)


def test_huge_in_both_directions_is_none():
    assert g.plan(20000, 18000, 1, *LAND, "fit") is None


def test_extreme_panorama_in_fit_mode_is_trimmed_slightly():
    p = g.plan(16512, 2656, 1, *PORT, "fit")
    assert p.mode == "fit" and p.shift == 3 and p.needs_fill
    assert p.crop == (8, 0, 2056, 332)


def test_trim_refused_when_too_much_would_be_lost():
    assert g.plan(20000, 2000, 1, *PORT, "fit") is None


def test_pixel_panorama():
    p = g.plan(16512, 2656, 1, *LAND, "fit")
    assert p.shift == 2 and p.mode == "cover"
    assert p.scale == pytest.approx(800 / 664)
    # Only the visible middle is decoded.
    assert p.decoded_w == int(1280 / p.scale) + 2 and p.decoded_h == 664
    assert p.crop[0] == (4128 - p.decoded_w) // 2


def test_rotated_crop_is_in_stored_coordinates():
    p = g.plan(3000, 30000, 6, *LAND, "fit")  # shown 30000x3000: landscape
    assert p.mode == "cover" and p.turns == 1
    # visible displayed region is wide; stored crop is therefore tall
    assert p.decoded_h > p.decoded_w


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


def test_uncropped_plan_covers_whole_image():
    p = g.plan(4080, 3072, 1, *LAND, "fit")
    assert p.crop == (0, 0, 2040, 1536)


def _corpus_ok():
    import os
    d = os.path.join(os.path.dirname(__file__), "corpus", "ok")
    return [os.path.join(d, n) for n in sorted(os.listdir(d))] if os.path.isdir(d) else []


@pytest.mark.parametrize("path", _corpus_ok())
@pytest.mark.parametrize("orientation", ["landscape", "portrait"])
@pytest.mark.parametrize("mm", ["fit", "fill"])
def test_every_corpus_photo_has_a_plan(path, orientation, mm):
    from frame.jpeginfo import inspect
    i = inspect(path)
    p = g.plan(i.width, i.height, i.orientation, *g.screen_size(orientation), mm)
    assert p is not None and p.decoded_w <= g.SCRATCH_W and p.decoded_h <= g.SCRATCH_H
