"""Decode-scale selection and placement math for the render pipeline. Pure Python.

Screen size always comes from the configured orientation (screen_size), so
portrait screen support needs no changes here.
"""

import math

PANEL_NATIVE_W = 800
PANEL_NATIVE_H = 1280
SCRATCH_W = 2048
SCRATCH_H = 2048
MAX_DECODE_SHIFT = 3  # jpegio scales 1/1 .. 1/8

# Clockwise quarter turns that show each EXIF orientation upright. Mirrored
# orientations (2, 4, 5, 7) use their nearest rotation: phones never write
# them, so a mirror-image result is acceptable.
_TURNS = {1: 0, 2: 0, 3: 2, 4: 2, 5: 3, 6: 1, 7: 1, 8: 3}
_ANGLES = (0.0, math.pi / 2, math.pi, -math.pi / 2)


def screen_size(orientation):
    """(width, height) of the logical screen for "landscape" or "portrait"."""
    if orientation == "portrait":
        return PANEL_NATIVE_W, PANEL_NATIVE_H
    return PANEL_NATIVE_H, PANEL_NATIVE_W


def quarter_turns(exif_orientation):
    return _TURNS.get(exif_orientation, 0)


def angle(turns):
    """rotozoom angle in radians, clockwise positive."""
    return _ANGLES[turns % 4]


def shifted(size, n):
    # Rounded up: the conservative choice when checking scratch capacity.
    return (size + (1 << n) - 1) >> n


def displayed(w, h, turns):
    """Size of a w x h bitmap after rotating by turns quarter turns."""
    return (h, w) if turns & 1 else (w, h)


def choose_mode(disp_w, disp_h, screen_w, screen_h, mismatch_mode):
    """'cover' when the photo shares the screen's orientation, else mismatch_mode.

    mismatch_mode is the portrait_mode setting: "fit" or "fill" ("fill" is
    cover). Square photos count as mismatched, so they are not cropped hard.
    """
    photo_landscape = disp_w > disp_h
    photo_portrait = disp_h > disp_w
    screen_landscape = screen_w >= screen_h
    if (photo_landscape and screen_landscape) or (photo_portrait and not screen_landscape):
        return "cover"
    return "cover" if mismatch_mode == "fill" else "fit"


def render_scale(disp_w, disp_h, screen_w, screen_h, mode):
    sx = screen_w / disp_w
    sy = screen_h / disp_h
    return max(sx, sy) if mode == "cover" else min(sx, sy)


class Plan:
    def __init__(self, shift, decoded_w, decoded_h, turns, mode, scale, needs_fill):
        self.shift = shift  # jpegio decode(scale=shift)
        self.decoded_w = decoded_w  # expected; render recomputes from the real bitmap
        self.decoded_h = decoded_h
        self.turns = turns
        self.angle = angle(turns)
        self.mode = mode
        self.scale = scale  # rotozoom scale
        self.needs_fill = needs_fill  # letterbox bars must be cleared first


def plan(img_w, img_h, exif_orientation, screen_w, screen_h, mismatch_mode,
         scratch_w=SCRATCH_W, scratch_h=SCRATCH_H):
    """Choose how to decode and place one photo. Returns a Plan, or None if no
    decode scale fits the scratch bitmap.

    Picks the smallest decode (largest shift) that still needs no upscaling,
    which saves decode time; small photos get the full-size decode instead.
    """
    turns = quarter_turns(exif_orientation)
    dw, dh = displayed(img_w, img_h, turns)
    mode = choose_mode(dw, dh, screen_w, screen_h, mismatch_mode)
    smallest_fit = None
    best = None
    for n in range(MAX_DECODE_SHIFT + 1):
        sw, sh = shifted(img_w, n), shifted(img_h, n)
        if sw > scratch_w or sh > scratch_h:
            continue
        if smallest_fit is None:
            smallest_fit = n
        sdw, sdh = displayed(sw, sh, turns)
        if render_scale(sdw, sdh, screen_w, screen_h, mode) <= 1.0:
            best = n
    if best is None:
        best = smallest_fit
    if best is None:
        return None
    return placement(shifted(img_w, best), shifted(img_h, best), best, turns,
                     screen_w, screen_h, mode)


def placement(bmp_w, bmp_h, shift, turns, screen_w, screen_h, mode):
    """Plan for an already-decoded bmp_w x bmp_h bitmap (render calls this with the real size)."""
    sdw, sdh = displayed(bmp_w, bmp_h, turns)
    s = render_scale(sdw, sdh, screen_w, screen_h, mode)
    # Half a pixel of slack: rounding at the edges is not worth a fill.
    needs_fill = sdw * s < screen_w - 0.5 or sdh * s < screen_h - 0.5
    return Plan(shift, bmp_w, bmp_h, turns, mode, s, needs_fill)
