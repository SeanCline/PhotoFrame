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
    """Size of a 1/2**n decode: TJpgDec drops the remainder (checked against
    the host build in tests/test_tjpgd_oracle.py)."""
    return size >> n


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
    def __init__(self, shift, crop, turns, mode, scale, needs_fill):
        self.shift = shift  # jpegio decode(scale=shift)
        # Region of the scaled image to decode, (x1, y1, x2, y2), x2/y2
        # exclusive: jpegio.decode's x1..y2. The whole image unless only part
        # is visible and the whole would not fit the scratch bitmap.
        self.crop = crop
        self.decoded_w = crop[2] - crop[0]
        self.decoded_h = crop[3] - crop[1]
        self.turns = turns
        self.angle = angle(turns)
        self.mode = mode
        self.scale = scale  # rotozoom scale
        self.needs_fill = needs_fill  # letterbox bars must be cleared first


def _visible_crop(sw, sh, turns, screen_w, screen_h, s):
    # The centred part of the scaled image that cover mode shows, plus a
    # pixel each side so rounding in rotozoom never exposes an edge.
    vw, vh = displayed(int(screen_w / s) + 2, int(screen_h / s) + 2, turns)
    vw, vh = min(vw, sw), min(vh, sh)
    x1, y1 = (sw - vw) // 2, (sh - vh) // 2
    return x1, y1, x1 + vw, y1 + vh


def plan(img_w, img_h, exif_orientation, screen_w, screen_h, mismatch_mode,
         scratch_w=SCRATCH_W, scratch_h=SCRATCH_H):
    """Choose how to decode and place one photo. Returns a Plan, or None if no
    decode scale fits the scratch bitmap (over about 18000 px on a side).

    Picks the smallest decode (largest shift) that still needs no upscaling,
    which saves decode time; small photos get the full-size decode instead.
    In cover mode a decode too big for scratch is cropped to what is visible,
    which is what lets panoramas through.
    """
    turns = quarter_turns(exif_orientation)
    dw, dh = displayed(img_w, img_h, turns)
    mode = choose_mode(dw, dh, screen_w, screen_h, mismatch_mode)
    first = None
    best = None
    for n in range(MAX_DECODE_SHIFT + 1):
        sw, sh = shifted(img_w, n), shifted(img_h, n)
        if sw == 0 or sh == 0:
            break
        sdw, sdh = displayed(sw, sh, turns)
        s = render_scale(sdw, sdh, screen_w, screen_h, mode)
        crop = (0, 0, sw, sh)
        if sw > scratch_w or sh > scratch_h:
            if mode != "cover":
                continue
            crop = _visible_crop(sw, sh, turns, screen_w, screen_h, s)
            if crop[2] - crop[0] > scratch_w or crop[3] - crop[1] > scratch_h:
                continue
        # Half a pixel of slack: rounding at the edges is not worth a fill.
        needs_fill = sdw * s < screen_w - 0.5 or sdh * s < screen_h - 0.5
        candidate = Plan(n, crop, turns, mode, s, needs_fill)
        if first is None:
            first = candidate
        if s <= 1.0:
            best = candidate
    if best is not None:
        return best
    if first is not None:
        return first
    return _trimmed(img_w, img_h, turns, screen_w, screen_h, mode, scratch_w, scratch_h)


def _trimmed(img_w, img_h, turns, screen_w, screen_h, mode, scratch_w, scratch_h):
    # Last resort for extreme panoramas (over 8x the scratch size): decode
    # the centred part that fits at 1/8 and lose the far edges, rather than
    # never showing the photo. Only small trims are accepted.
    n = MAX_DECODE_SHIFT
    sw, sh = shifted(img_w, n), shifted(img_h, n)
    cw, ch = min(sw, scratch_w), min(sh, scratch_h)
    if cw * ch == 0 or cw < sw * 0.9 or ch < sh * 0.9:
        return None
    x1, y1 = (sw - cw) // 2, (sh - ch) // 2
    sdw, sdh = displayed(sw, sh, turns)
    s = render_scale(sdw, sdh, screen_w, screen_h, mode)
    return Plan(n, (x1, y1, x1 + cw, y1 + ch), turns, mode, s, True)
