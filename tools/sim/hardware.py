"""Desktop implementation of the `hw` interface that frame.app drives.

Time is virtual (advance() moves it), the SD card is a folder, each frame the
panel would show is kept as an image, and the network is the local machine
only: the web UI listens on 127.0.0.1 and NTP fails, as when the frame is
offline. No traffic leaves the computer.
"""

import socket

import numpy as np
from PIL import Image, ImageDraw

from frame import geometry
from tools.sim import fakes


class SimDisplay:
    def __init__(self, orientation, on_frame=None):
        w, h = geometry.screen_size(orientation)
        self.width, self.height = w, h
        self.bitmaps = [fakes.Bitmap(w, h, 65536), fakes.Bitmap(w, h, 65536)]
        self.front = 0
        self.brightness = None
        self.frames = []  # (kind, PIL image)
        self.on_frame = on_frame

    @property
    def back(self):
        return self.bitmaps[1 - self.front]

    def show_back(self):
        self.front = 1 - self.front
        self._emit("photo", Image.fromarray(fakes.to_rgb(self.bitmaps[self.front])))

    def show_message(self, text):
        img = Image.new("RGB", (self.width, self.height))
        d = ImageDraw.Draw(img)
        d.multiline_text((self.width // 2, self.height // 2), text, fill="white",
                         anchor="mm", align="center", font_size=36)
        self._emit("message", img)

    def set_brightness(self, level):
        self.brightness = level

    def _emit(self, kind, img):
        self.frames.append((kind, img))
        # Tests look at the last few; a long `simulate run` would otherwise
        # hold every screen it ever showed.
        del self.frames[:-8]
        if self.on_frame:
            self.on_frame(kind, img)

    def screen(self):
        """What the panel shows now, as a PIL image."""
        return self.frames[-1][1] if self.frames else None


class SimRTC:
    def __init__(self, t=None):
        self.t = t  # (y, mo, d, h, mi, s) or None after power loss
        self.writes = []

    def read(self):
        return self.t

    def write(self, *t):
        self.writes.append(t)
        self.t = t[:6]


class LocalPool:
    """socket module stand-in that only reaches this computer."""

    AF_INET = socket.AF_INET
    SOCK_STREAM = socket.SOCK_STREAM
    SOCK_DGRAM = socket.SOCK_DGRAM
    SOL_SOCKET = socket.SOL_SOCKET
    SO_REUSEADDR = socket.SO_REUSEADDR

    def socket(self, *a):
        return socket.socket(*a)

    def getaddrinfo(self, host, port, *a):
        if host not in ("127.0.0.1", "localhost"):
            raise OSError("simulator is offline (%s)" % host)
        return socket.getaddrinfo(host, port, *a)


class SimReset(BaseException):
    """hw.reset() was called; on the board nothing after it runs."""


class SimHardware:
    web_host = "127.0.0.1"
    displayio = fakes.displayio
    bitmaptools = fakes.bitmaptools
    jpegio = fakes.jpegio

    def __init__(self, sd_root, utc_start, rtc=None, wifi=True, web_port=0,
                 sd_present=True, on_frame=None):
        self.sd_root = sd_root
        self.sd_present = sd_present
        self.t = 0.0
        self.utc0 = utc_start
        self.rtc_dev = rtc
        self.wifi = wifi
        self.web_port = web_port
        self.on_frame = on_frame
        self.display = None
        self.watchdog = None
        self.fed = 0
        self.messages = []
        self.connected = False
        self.c6 = "esp32c6 ESP-Hosted 2.12.13"
        self.c6_error = None
        self.c6_image = None

    # time
    def monotonic(self):
        return self.t

    def advance(self, s):
        self.t += s

    def sleep(self, s):
        self.t += s

    def utc(self):
        return int(self.utc0 + self.t)

    def set_utc(self, t):
        self.utc0 = t - self.t

    # watchdog
    def watchdog_start(self, timeout_s):
        self.watchdog = timeout_s

    def feed(self):
        self.fed += 1

    # storage and display
    def mount_sd(self):
        if not self.sd_present:
            raise OSError("no card")
        return self.sd_root

    def boot_message(self, text):
        self.messages.append(text)

    def make_display(self, panel_rev, orientation):
        self.display = SimDisplay(orientation, self.on_frame)
        return self.display

    def rtc(self):
        return self.rtc_dev

    # network
    def c6_version(self):
        return self.c6

    def c6_update(self, path, progress):
        if self.c6_error:
            raise self.c6_error
        with open(path, "rb") as f:
            self.c6_image = f.read()
        progress(len(self.c6_image))

    def reset(self):
        raise SimReset

    def wifi_connect(self, ssid, password):
        if not self.wifi:
            raise OSError("no network named %s" % ssid)
        self.connected = True
        return LocalPool()

    def wifi_connected(self):
        return self.connected

    def address(self):
        return "127.0.0.1" if self.connected else None


def screen_array(display):
    return np.asarray(display.screen())
