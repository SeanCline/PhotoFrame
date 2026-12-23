# PhotoFrame

A digital photo frame for the Guition JC8012P4A1 board (ESP32-P4 with an
ESP32-C6 for Wi-Fi, 10.1" 800×1280 screen, microSD), written in
CircuitPython.

Photos are JPEGs in a folder on the microSD card. The frame shows them as a
slideshow, upright according to their EXIF orientation, and turns the screen
off overnight on a schedule. If it has Wi-Fi, it serves a password-protected
page on the home network for adding, browsing and deleting photos. It has no
cloud service, no account and no app. It also runs without Wi-Fi, straight
from the card.

`hardware/stand.scad` is a 3D-printable stand that screws to the back of
the board with six M2.5 button-head screws. There's 3 mm of plastic under
each head, so about 6 mm long.

## What you need

- A Guition JC8012P4A1 board.
- A microSD card, FAT32-formatted.
- Python 3 on a computer, with `pip install esptool`.
- Only to back up the Wi-Fi chip's firmware or to flash it directly: a 3.3 V
  USB-serial adapter (CP2102, CH340, FT232 or similar) and four or five
  jumper wires.

## Flashing

The board has three USB-C ports, all on the ESP32-P4. Any of them powers it.
To tell them apart, plug each in and watch Device Manager (or `ls /dev/tty*`):

| Port | Wired to | Shows up as | Use it for |
| --- | --- | --- | --- |
| UART | a CH340 to the P4's UART0 | `USB-SERIAL CH340 (COMx)` | esptool, every step below |
| USB (high speed) | the P4's USB 2.0 OTG | nothing until CircuitPython runs, then the `CIRCUITPY` drive | step 5 onward |
| USB1 (full speed) | the P4's own USB serial/JTAG | `USB JTAG/serial debug unit` (also a COM port) | not needed |

The ESP32 chips have no DFU mode. esptool talks to their ROM bootloader
instead, and normally puts them into it on its own. If it can't, hold
**BOOT**, tap **RST**, release **BOOT**, and try again.

### 1. Get the firmware

Stock CircuitPython has no build for this board, and its ESP32-P4 builds
leave Wi-Fi off, so the board definitions in `firmware/boards/` are built
by the **Firmware** workflow on GitHub Actions. Run it from the Actions
tab, or push a change under `firmware/`. Download the artifacts from the
run's summary page:

| Artifact | What it is |
| --- | --- |
| `guition_jc8012p4a1` | CircuitPython for ESP32-P4 chips that report revision v1.x |
| `guition_jc8012p4a1_rev3` | CircuitPython for ESP32-P4 chips that report revision v3.x |
| `c6_updater`, `c6_updater_rev3` | installs the Wi-Fi firmware on the ESP32-C6; for ESP32-P4 v1.x and v3.x |
| `esp32c6-hosted` | the Wi-Fi firmware by itself (ESP-Hosted 2.12.13), for flashing through CN5 |

The two chip revisions need different builds; a build for one won't boot on
the other. To find out which one you have, connect the board's USB-serial
port (the one that shows up as a CH340 serial device) and run:

```
esptool --port COM5 chip-id
```

Look for `Chip type: ESP32-P4 (revision v1.3)` or similar in the output.
Use `/dev/ttyUSB0` or the equivalent instead of `COM5` on Linux and macOS.

### 2. Back up and erase the ESP32-P4

Save Guition's factory demo first, so it can go back on later. This reads
the whole flash, which takes a few minutes:

```
esptool --port COM5 --baud 921600 read-flash 0 ALL p4-factory.bin
```

If it fails partway, run it again without `--baud 921600`. It's slower, but
some v3.x chips have trouble switching speed.

Then erase it:

```
esptool --port COM5 erase-flash
```

To put the demo back later: `esptool --port COM5 write-flash 0x0 p4-factory.bin`.

### 3. Flash the ESP32-C6

The ESP32-P4 has no radio. Wi-Fi goes through the ESP32-C6, which runs
Espressif's ESP-Hosted firmware. CircuitPython's driver has to match the
version on the C6. Boards have shipped with 2.3.2, which is too old to
connect, so replace it with the one built alongside the CircuitPython
firmware.

The updater is a program for the ESP32-P4 that does this over the board's own
wiring. Use the artifact that matches the revision from step 1:

```
esptool --port COM5 write-flash 0x0 c6-updater.bin
```

Then open the same port in a serial terminal at 115200 baud. The update takes
a minute or two and restarts the board once. Keep the power on until this
appears, then go on to step 4:

```
*** DONE: the C6 runs ESP-Hosted 2.12.13. Now flash CircuitPython to the ESP32-P4. ***
```

This only has to be done once. It also works on a board that already runs the
frame: flash the updater without erasing, then CircuitPython again. The files
on `CIRCUITPY` stay.

Guition's C6 firmware can't be read back this way. If you want to be able to
restore it, make a copy first, as described next.

#### Through CN5 instead

This needs a USB-serial adapter, but works whatever state the C6 is in.

The C6 is programmed through **CN5**, a 2×3 header (or pads) beside it.
Pin 1 has the square pad:

| CN5 pin | Signal | Connect to |
| --- | --- | --- |
| 1 | 3V3 | nothing; the board powers itself |
| 2 | GND | adapter GND |
| 3 | C6 TX | adapter RX |
| 4 | C6 RX | adapter TX |
| 5 | IO9 (boot) | GND while flashing |
| 6 | EN (reset) | touch to GND briefly to reset |

1. Power the board from any of its USB ports. Leave the ESP32-P4 erased, as
   step 2 left it. The P4 also drives the C6's reset line, and CircuitPython
   would interfere.
2. Connect GND, TX and RX as above. Connect pin 5 to GND.
3. Touch pin 6 to GND and release it. The C6 is now waiting for esptool.
4. Back up Guition's C6 firmware, using the adapter's port:

   ```
   esptool --chip esp32c6 --port COM7 --before no-reset read-flash 0 ALL c6-factory.bin
   ```

5. Flash ours:

   ```
   esptool --chip esp32c6 --port COM7 --before no-reset write-flash 0x0 esp32c6-hosted.bin
   ```

6. Disconnect pin 5, then touch pin 6 to GND once more so the new firmware
   starts. Disconnect the adapter.

The factory demo expects the factory C6 firmware, so restore `c6-factory.bin`
the same way if you put `p4-factory.bin` back.

### 4. Flash CircuitPython to the ESP32-P4

Use the build that matches the revision from step 1:

```
esptool --port COM5 write-flash 0x0 firmware.bin
```

Tap **RST** when it finishes.

### 5. Copy the frame onto it

Connect the board's high-speed USB port. A drive called `CIRCUITPY`
appears. From this repository, run:

```
python tools/deploy.py E:
```

`E:` stands for the `CIRCUITPY` drive (on Linux and macOS, use its mount
point). The script only copies files: `circuitpy/` in this repository is
laid out exactly as the drive should be, so dragging its contents onto
`CIRCUITPY` works just as well. No CircuitPython libraries are needed.

### 6. Set up the SD card

With the SD card in this computer, run:

```
python tools/deploy.py E: --sd F:
```

`F:` is the SD card. This copies [`sd/frame.toml`](sd/frame.toml) to it,
with `utc_offset_hours` and `dst` set to this computer's time zone. If the
card already has a `frame.toml`, it's left alone. You can also copy the
file by hand. Then edit `frame.toml` on the card. Every setting is in it,
with a comment and its default:

| Setting | Default | Meaning |
| --- | --- | --- |
| `wifi_ssid`, `wifi_password` | empty | the home network; empty runs from the card alone |
| `web_password` | empty | password for the photo page; empty turns the page off |
| `seconds_per_photo` | `60` | how long each photo stays up |
| `order` | `"random"` | play order: `"random"`, `"name"` or `"date"` (oldest first); see below |
| `orientation` | `"landscape"` | or `"portrait"` |
| `portrait_mode` | `"fit"` | photos that don't match the screen: `"fit"` (whole photo) or `"fill"` (cropped) |
| `brightness` | `0.8` | 0.0 to 1.0 |
| `display_on`, `display_off` | `"07:00"`, `"22:00"` | screen schedule, local 24-hour time; equal times mean always on |
| `utc_offset_hours` | `-5` | standard (winter) time; -5 is US Eastern, -8 US Pacific |
| `dst` | `"us"` | `"us"` applies US daylight saving; `"none"` never changes the clock |
| `ntp_server` | `"pool.ntp.org"` | where the clock is set from |
| `panel` | `"auto"` | screen revision; see below |

With `order = "date"`, the frame uses the date the photo was taken, which
cameras save inside the file. If there isn't one, it uses a date in the file
name, such as `PXL_20260307_161103.jpg`, and then the file's own date.
Reading the dates makes startup slower; `frame.log` says by how much.
Changes to `order` take effect at the next start. Older cards may have
`shuffle` instead: `true` means `"random"` and `false` means `"name"`.

The frame creates `photos/` on the card itself.

Put the card in the frame and power it up. With no photos on the card, the
screen shows the address of the photo page. Sign in with any user name and
`web_password`. You can also copy JPEGs straight into `photos/` from a
computer.

Leave `CIRCUITPY_WIFI_SSID` and `CIRCUITPY_WEB_API_PASSWORD` out of
CircuitPython's `settings.toml`. If they are set, CircuitPython opens its
own web workflow server as well.

## If something is wrong

- **Black screen.** The panel came in two versions. `panel = "auto"` picks
  `v2` on the v3.x chip build and `v1` otherwise. If the screen stays dark,
  set `panel = "v2"` when the code on the back of the case is 2628 or
  higher, and `"v1"` when it is lower.
- **Errors and skipped photos** are written to `frame.log` on the SD card.
  You can also watch the serial console on the high-speed USB port.
- **"Can't read the photo card".** The card stopped answering and the frame
  can't get it back by itself. Unplug the frame for a few seconds: only
  losing power resets the card. This doesn't delete any photos.
- **Screen dark and no `CIRCUITPY` drive.** After three crashes in a row
  the frame stops restarting and stays in CircuitPython's safe mode, where
  the drive appears again. If it's stuck restarting before that, tap **RST**,
  then press **BOOT** for a second straight after. Holding BOOT while RST is
  released starts the bootloader instead. Fix the cause, or rename `code.py`
  to stop the frame, then tap **RST**.
- **No Wi-Fi.** Check `frame.log`. If the C6 still has its factory
  firmware, flash it (step 3). If the frame connects but can't be reached,
  check that the router allows connections between Wi-Fi devices.

## Development

Everything except the screen and the radio runs on a desktop:

```
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt     # .venv/bin/ on Linux and macOS
.venv/Scripts/python tools/tjpgd_host/build.py
.venv/Scripts/python -m pytest
.venv/Scripts/python -m tools.simulate run path/to/sd   # screen.png + http://127.0.0.1:8080/
```

| Path | Contents |
| --- | --- |
| `circuitpy/` | what goes on `CIRCUITPY`: `code.py`, `boot.py`, `safemode.py`, the application in `frame/`, and `sd/`, where the card is mounted |
| `firmware/boards/` | CircuitPython board definitions, built by `.github/workflows/firmware.yml` |
| `firmware/patches/` | fixes to CircuitPython and ESP-IDF that the build applies |
| `firmware/c6_updater/` | the ESP32-P4 program that updates the ESP32-C6, built by the same workflow |
| `hardware/` | the stand (OpenSCAD) |
| `tools/sim/`, `tools/simulate.py` | the whole frame on a desktop |
| `tools/tjpgd_host/` | CircuitPython's JPEG decoder (TJpgDec) built for the desktop |
| `tools/display_test.py` | starts the display step by step on the board, to find what crashes |
| `tools/wifi_test.py` | checks the Wi-Fi chip and connection on the board |
| `tools/initseq.py` | converts panel init code into `circuitpy/frame/panels.py` |
| `tests/` | pytest suite |

## License

MIT; see `LICENSE`. `tools/tjpgd_host/tjpgd.c` and `tjpgd.h` are ChaN's
TJpgDec, under its own permissive license (see the file headers).
