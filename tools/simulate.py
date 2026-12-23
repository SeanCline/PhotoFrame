"""Desktop simulator for the photo frame.

  python -m tools.simulate render PHOTO_DIR OUT_DIR [--orientation portrait] [--mode fill]
      Push each photo through the device pipeline (jpeginfo -> plan -> TJpgDec
      -> rotozoom) and save what the panel would show, plus a reference
      rendering (Pillow, Lanczos) and the PSNR between them.

  python -m tools.simulate run SD_DIR [--port 8080]
      Run the whole frame against SD_DIR (photos/, frame.toml) in real time.
      The current screen is written to SD_DIR/screen.png and the web UI is
      served on http://127.0.0.1:PORT/ (localhost only).

Build the decoder first: python tools/tjpgd_host/build.py
"""

import argparse
import math
import os
import sys
import time

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
# Appended, not prepended: circuitpy/code.py would shadow the standard library's code module.
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "circuitpy"))

from frame import geometry  # noqa: E402
from frame.render import Renderer, RenderError  # noqa: E402
from tools.sim import fakes  # noqa: E402
from tools.sim.hardware import SimHardware  # noqa: E402


def reference(path, screen_w, screen_h, plan):
    """What an ideal renderer would show: EXIF-rotated, Lanczos-scaled."""
    img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    w, h = img.size
    s = geometry.render_scale(w, h, screen_w, screen_h, plan.mode)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    img = img.resize((nw, nh), Image.Resampling.LANCZOS)
    out = Image.new("RGB", (screen_w, screen_h))
    out.paste(img, ((screen_w - nw) // 2, (screen_h - nh) // 2))
    return out


def psnr(a, b, slack=2):
    """PSNR over the central region, at the best alignment within +-slack
    pixels: the reference and the device may centre an image half a pixel
    apart, which says nothing about sampling quality."""
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    h, w = a.shape[:2]
    m = 8
    core = a[m:h - m, m:w - m]
    best = 0.0
    for dy in range(-slack, slack + 1):
        for dx in range(-slack, slack + 1):
            other = b[m + dy:h - m + dy, m + dx:w - m + dx]
            mse = np.mean((core - other) ** 2)
            best = max(best, float("inf") if mse == 0 else 10 * math.log10(255 ** 2 / mse))
    return best


def cmd_render(args):
    sw, sh = geometry.screen_size(args.orientation)
    r = Renderer(fakes.displayio, fakes.bitmaptools, fakes.jpegio, sw, sh)
    dest = fakes.Bitmap(sw, sh, 65536)
    os.makedirs(args.out, exist_ok=True)
    for name in sorted(os.listdir(args.photos)):
        path = os.path.join(args.photos, name)
        if not os.path.isfile(path):
            continue
        t = time.perf_counter()
        try:
            info, plan = r.render(path, dest, args.mode)
        except RenderError as e:
            print("%-28s SKIP %s" % (name, e))
            continue
        dt = time.perf_counter() - t
        shown = Image.fromarray(fakes.to_rgb(dest))
        stem = os.path.splitext(name)[0]
        shown.save(os.path.join(args.out, stem + ".frame.png"))
        ref = reference(path, sw, sh, plan)
        ref.save(os.path.join(args.out, stem + ".ref.png"))
        print("%-28s %5dx%-5d o%d %-5s 1/%d crop %-24s x%.3f  %.2fs  PSNR %.1f dB" % (
            name, info.width, info.height, info.orientation, plan.mode, 1 << plan.shift,
            plan.crop, plan.scale, dt, psnr(shown, ref)))


def cmd_run(args):
    hw = SimHardware(args.sd, int(time.time()), web_port=args.port)
    hw.monotonic = time.monotonic
    hw.sleep = time.sleep
    t0 = time.time()
    hw.utc = lambda: int(time.time())
    hw.set_utc = lambda t: None
    screen = os.path.join(args.sd, "screen.png")
    hw.on_frame = lambda kind, img: img.save(screen)

    from frame.app import App
    from frame.log import Log
    log = Log(clock_text=lambda: "%7.1f" % (time.time() - t0))
    app = App(hw, log)
    app.start()
    print("screen: %s" % screen)
    app.run()


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("photos")
    r.add_argument("out")
    r.add_argument("--orientation", default="landscape", choices=["landscape", "portrait"])
    r.add_argument("--mode", default="fit", choices=["fit", "fill"])
    r.set_defaults(func=cmd_render)
    run = sub.add_parser("run")
    run.add_argument("sd")
    run.add_argument("--port", type=int, default=8080)
    run.set_defaults(func=cmd_run)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
