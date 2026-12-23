"""The device side of the `hw` interface used by frame.app (CircuitPython only).

Kept thin on purpose: everything that can be decided without hardware lives
in the pure modules. tools/sim/hardware.py implements the same interface on
the desktop. Needs the guition_jc8012p4a1 board build (firmware/boards) for
board pin names and Wi-Fi.
"""

import time

import bitmaptools
import board
import digitalio
import displayio
import framebufferio
import jpegio
import microcontroller
import mipidsi
import pwmio
import rtc

from frame import panels, schedule

BACKLIGHT_HZ = 1000  # what espframe drives the MP3202 EN pin at
BOOT_BRIGHTNESS = 0.5
HEALTHY_S = 120  # up this long without a crash: clear safemode.py's crash count


class Display:
    """Two screen-sized bitmaps: one shown, one being drawn ("back")."""

    def __init__(self, panel_rev, orientation):
        self.panel_rev, self.orientation = panel_rev, orientation
        p = panels.PANELS[panel_rev]
        # Panel reset is not handled by mipidsi; hold it released for good.
        self._reset = digitalio.DigitalInOut(board.LCD_RESET)
        self._reset.switch_to_output(True)
        time.sleep(0.005)
        self._reset.value = False
        time.sleep(0.01)
        self._reset.value = True
        time.sleep(0.12)

        self._bus = mipidsi.Bus(minimum_frequency=p["lane_mbps"] * 1000000, num_lanes=2)
        hs, vs = p["hsync"], p["vsync"]
        self._fb = fb = mipidsi.Display(
            self._bus, p["init_sequence"],
            width=panels.NATIVE_WIDTH, height=panels.NATIVE_HEIGHT,
            hsync_pulse_width=hs[0], hsync_back_porch=hs[1], hsync_front_porch=hs[2],
            vsync_pulse_width=vs[0], vsync_back_porch=vs[1], vsync_front_porch=vs[2],
            pixel_clock_frequency=p["pixel_clock_hz"], color_depth=16,
            backlight_pin=None)  # driven below at a frequency the MP3202 accepts
        self._backlight = pwmio.PWMOut(board.LCD_BACKLIGHT, frequency=BACKLIGHT_HZ, duty_cycle=0)
        # The panel is native portrait; landscape is a 90 degree rotation.
        rotation = 90 if orientation == "landscape" else 0
        self.display = framebufferio.FramebufferDisplay(fb, rotation=rotation, auto_refresh=False)
        w, h = self.display.width, self.display.height

        shader = displayio.ColorConverter(input_colorspace=displayio.Colorspace.RGB565_SWAPPED)
        self._bitmaps = [displayio.Bitmap(w, h, 65536), displayio.Bitmap(w, h, 65536)]
        self._grids = [displayio.TileGrid(b, pixel_shader=shader) for b in self._bitmaps]
        self._photos = displayio.Group()
        for g in self._grids:
            self._photos.append(g)
        self._grids[1].hidden = True
        self._front = 0
        self._message = None
        self.display.root_group = self._photos
        self.display.refresh()

    @property
    def back(self):
        return self._bitmaps[1 - self._front]

    def show_back(self):
        self._grids[self._front].hidden = True
        self._front = 1 - self._front
        self._grids[self._front].hidden = False
        self.display.root_group = self._photos
        self.display.refresh()

    def show_message(self, text):
        # Built-in terminalio, so the frame needs no libraries in /lib.
        import terminalio
        font = terminalio.FONT
        gw, gh = font.get_bounding_box()[:2]
        lines = text.split("\n")
        cols = max(len(line) for line in lines)
        palette = displayio.Palette(2)
        palette[0] = 0x000000
        palette[1] = 0xFFFFFF
        # One spare column: a full row would wrap before the "\r\n" and scroll.
        grid = displayio.TileGrid(font.bitmap, pixel_shader=palette, width=cols + 1,
                                  height=len(lines), tile_width=gw, tile_height=gh)
        scale = 3
        group = displayio.Group(scale=scale,
                                x=(self.display.width - cols * gw * scale) // 2,
                                y=(self.display.height - len(lines) * gh * scale) // 2)
        group.append(grid)
        term = terminalio.Terminal(grid, font)
        centred = []
        for line in lines:
            pad = (cols - len(line)) // 2
            centred.append(" " * pad + line + " " * (cols - len(line) - pad))
        term.write("\r\n".join(centred))
        self.display.root_group = group
        self.display.refresh()

    def set_brightness(self, level):
        self._backlight.duty_cycle = int(max(0.0, min(1.0, level)) * 65535)

    def deinit(self):
        displayio.release_displays()
        for part in (self._fb, self._bus, self._backlight, self._reset):
            try:
                part.deinit()
            except (AttributeError, RuntimeError, ValueError):
                pass  # already released along with the display


class Hardware:
    displayio = displayio
    bitmaptools = bitmaptools
    jpegio = jpegio

    def __init__(self):
        self._radio = None
        self._display = None  # put up by boot_message, handed over by make_display
        self._boot_text = None
        self._healthy = False
        # Speaker amplifier off: audio is unused and a floating enable hisses.
        self._amp = digitalio.DigitalInOut(board.SPEAKER_ENABLE)
        self._amp.switch_to_output(False)

    # time. monotonic() is a float; CircuitPython floats lose resolution as
    # uptime grows (about 2 s after 100 days), which the loop tolerates.
    def monotonic(self):
        return time.monotonic()

    def sleep(self, s):
        time.sleep(s)

    def utc(self):
        return int(time.time())

    def set_utc(self, t):
        days = t // schedule.DAY
        y, mo, d = schedule.civil_from_days(days)
        secs = t - days * schedule.DAY
        rtc.RTC().datetime = time.struct_time(
            (y, mo, d, secs // 3600, secs // 60 % 60, secs % 60, schedule.weekday(days), -1, -1))

    # watchdog
    def watchdog_start(self, timeout_s):
        from watchdog import WatchDogMode
        wd = microcontroller.watchdog
        wd.timeout = timeout_s
        wd.mode = WatchDogMode.RESET

    def feed(self):
        microcontroller.watchdog.feed()
        if not self._healthy and time.monotonic() > HEALTHY_S:
            self._healthy = True
            nvm = getattr(microcontroller, "nvm", None)
            if nvm is not None and nvm[0] != 0:
                nvm[0] = 0

    # storage
    def mount_sd(self):
        import sdioio
        import storage
        sd = sdioio.SDCard(clock=board.SD_CLK, command=board.SD_CMD,
                           data=[board.SD_D0, board.SD_D1, board.SD_D2, board.SD_D3],
                           frequency=40000000)
        storage.mount(storage.VfsFat(sd), "/sd")
        return "/sd"

    def boot_message(self, text):
        print(text)
        if text == self._boot_text:
            return
        # The panel revision is set in frame.toml, which can't be read yet,
        # so guess it from the build. If the guess is wrong the screen just
        # stays dark, and make_display starts over with the configured one.
        if self._display is None:
            try:
                self._display = Display(panels.resolve("auto", board.board_id), "landscape")
                self._display.set_brightness(BOOT_BRIGHTNESS)
            except Exception as e:  # the console still has the message
                print("display: %s" % e)
                return
        self._display.show_message(text)
        self._boot_text = text

    def make_display(self, panel_rev, orientation):
        panel_rev = panels.resolve(panel_rev, board.board_id)
        d, self._display = self._display, None
        if d is not None:
            if (d.panel_rev, d.orientation) == (panel_rev, orientation):
                return d
            d.deinit()
        return Display(panel_rev, orientation)

    def rtc(self):
        import busio
        from frame.rtc_rx8025 import RX8025T
        return RX8025T(busio.I2C(board.I2C_SCL, board.I2C_SDA, frequency=400000))

    # network
    def wifi_connect(self, ssid, password):
        import socketpool
        import wifi
        radio = wifi.radio
        radio.hostname = "photoframe"
        # In power save the ESP-Hosted C6 misses broadcast and ARP frames, so
        # phones intermittently cannot reach the web UI (CircuitPython issue
        # 11682, worst with 6 GHz enabled on the router). The frame is mains
        # powered; save nothing.
        try:
            radio.power_management = wifi.PowerManagement.NONE
        except (AttributeError, NotImplementedError, ValueError):
            pass
        radio.connect(ssid, password, timeout=20)
        self._radio = radio
        return socketpool.SocketPool(radio)

    def wifi_connected(self):
        return self._radio is not None and self._radio.connected

    def address(self):
        return str(self._radio.ipv4_address) if self._radio else None
