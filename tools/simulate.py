"""Run the whole frame on a desktop against a folder laid out like the SD card.

  python -m tools.simulate SD_DIR [--port 8080]

The current screen is written to SD_DIR/screen.png and the web page is served
on http://127.0.0.1:PORT/ (localhost only). Build the decoder first:
python tools/tjpgd_host/build.py
"""

import argparse
import os
import sys
import time

# Appended, not prepended: circuitpy/code.py would shadow the standard library's code module.
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "circuitpy"))

from frame.app import App  # noqa: E402
from frame.log import Log  # noqa: E402
from tools.sim.hardware import SimHardware  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("sd")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()

    hw = SimHardware(args.sd, int(time.time()), web_port=args.port)
    hw.monotonic = time.monotonic
    hw.sleep = time.sleep
    hw.utc = lambda: int(time.time())
    hw.set_utc = lambda t: None
    screen = os.path.join(args.sd, "screen.png")
    hw.on_frame = lambda kind, img: img.save(screen)
    t0 = time.time()
    app = App(hw, Log(clock_text=lambda: "%7.1f" % (time.time() - t0)))
    app.start()
    print("screen: %s" % screen)
    app.run()


if __name__ == "__main__":
    main()
