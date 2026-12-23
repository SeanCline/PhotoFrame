"""Start the display one step at a time, to find the step that crashes the board.

Open this in Thonny and run it on the board, with code.py and safemode.py on
CIRCUITPY renamed so that neither restarts the board. Uses frame/panels.py
from the drive. The steps match Display.__init__ in frame/hardware.py.
"""

import time

PANEL = "v2"  # "v1" or "v2"


def step(text):
    # A crash takes unsent console output with it, so let each line get out
    # before doing what it announces.
    print(text)
    time.sleep(1)


step("1 imports")
import board  # noqa: E402
import digitalio  # noqa: E402
import displayio  # noqa: E402
import framebufferio  # noqa: E402
import microcontroller  # noqa: E402
import mipidsi  # noqa: E402
import pwmio  # noqa: E402

from frame import panels  # noqa: E402

print(board.board_id, "last reset:", microcontroller.cpu.reset_reason)
displayio.release_displays()
p = panels.PANELS[PANEL]
hs, vs = p["hsync"], p["vsync"]

step("2 panel reset")
reset = digitalio.DigitalInOut(board.LCD_RESET)
reset.switch_to_output(True)
time.sleep(0.005)
reset.value = False
time.sleep(0.01)
reset.value = True
time.sleep(0.12)

step("3 DSI bus")
bus = mipidsi.Bus(minimum_frequency=p["lane_mbps"] * 1000000, num_lanes=2)

step("4 panel init and video")
fb = mipidsi.Display(
    bus, p["init_sequence"],
    width=panels.NATIVE_WIDTH, height=panels.NATIVE_HEIGHT,
    hsync_pulse_width=hs[0], hsync_back_porch=hs[1], hsync_front_porch=hs[2],
    vsync_pulse_width=vs[0], vsync_back_porch=vs[1], vsync_front_porch=vs[2],
    pixel_clock_frequency=p["pixel_clock_hz"], color_depth=16, backlight_pin=None)

step("5 backlight PWM, still off")
backlight = pwmio.PWMOut(board.LCD_BACKLIGHT, frequency=1000, duty_cycle=0)

step("6 framebuffer display")
display = framebufferio.FramebufferDisplay(fb, rotation=90, auto_refresh=False)
print(display.width, "x", display.height)

step("7 photo bitmaps")
photos = [displayio.Bitmap(display.width, display.height, 65536) for _ in range(2)]

step("8 draw colour bars")
palette = displayio.Palette(8)
for i, c in enumerate((0xFFFFFF, 0xFFFF00, 0x00FFFF, 0x00FF00, 0xFF00FF, 0xFF0000, 0x0000FF, 0x000000)):
    palette[i] = c
bars = displayio.Bitmap(16, 10, 8)
for x in range(16):
    for y in range(10):
        bars[x, y] = x // 2
group = displayio.Group(scale=80)
group.append(displayio.TileGrid(bars, pixel_shader=palette))
display.root_group = group
display.refresh()

for percent in (5, 10, 25, 50, 75, 100):
    step("9 backlight %d%%" % percent)
    backlight.duty_cycle = 65535 * percent // 100
    time.sleep(1)

print("done: eight colour bars should be on the screen, white on the left")
