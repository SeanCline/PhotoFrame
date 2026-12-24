"""Desktop implementation of the `hw` interface that frame.app drives.

Time is virtual (advance() moves it), the SD card is a folder, each frame the
panel would show is kept as an image, and the network is the local machine
only: the web UI listens on 127.0.0.1 and NTP fails, as when the frame is
offline. No traffic leaves the computer.
"""

import socket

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
        # Tests look at the last few; a long simulator run would otherwise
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
        self.sd_hung = False
        self.remount_fixes = True
        self.remounts = 0
        self.usb = False  # a computer is connected
        self.usb_locked = False  # it has the card's drive
        self.usb_writable = False
        self.usb_mount_error = None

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

    def card_ok(self):
        return self.sd_present and not self.sd_hung

    def remount_sd(self):
        self.remounts += 1
        self.usb_writable = False
        if self.remount_fixes:
            self.sd_hung = False
        if self.sd_hung:
            raise OSError("card does not answer")
        return self.mount_sd()

    def usb_connected(self):
        return self.usb

    def lend_card(self):
        self.usb_writable = True
        return True

    def computer_has_card(self):
        return self.usb_locked

    def take_card_back(self):
        if self.usb_locked:
            return False
        self.usb_writable = False
        if self.usb_mount_error is not None:
            raise self.usb_mount_error
        return True

    def boot_message(self, text):
        self.messages.append(text)

    def make_display(self, panel_rev, orientation):
        self.display = SimDisplay(orientation, self.on_frame)
        return self.display

    def rtc(self):
        return self.rtc_dev

    # network
    def wifi_connect(self, ssid, password):
        if not self.wifi:
            raise OSError("no network named %s" % ssid)
        self.connected = True
        return LocalPool()

    def wifi_connected(self):
        return self.connected

    def address(self):
        return "127.0.0.1" if self.connected else None
