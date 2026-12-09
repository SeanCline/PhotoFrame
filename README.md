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
the board.

## What you need

- A Guition JC8012P4A1 board.
- A microSD card, FAT32-formatted.
- Python 3 on a computer, with `pip install esptool`.

## Flashing

### 1. Get the firmware

Stock CircuitPython has no build for this board, and its ESP32-P4 builds
leave Wi-Fi off, so the board definitions in `firmware/boards/` are built
by the **Firmware** workflow on GitHub Actions. Run it from the Actions
tab, or push a change under `firmware/`. Each run produces two artifacts:

| Artifact | For chips that report |
| --- | --- |
| `guition_jc8012p4a1` | revision v1.x |
| `guition_jc8012p4a1_rev3` | revision v3.x |

The two chip revisions need different builds; a build for one won't boot on
the other. To find out which one you have, connect the board's USB-serial
port (the one that shows up as a CH340 serial device) and run:

```
esptool --port COM5 chip-id
```

Look for `Chip type: ESP32-P4 (revision v1.3)` or similar in the output.
Use `/dev/ttyUSB0` or the equivalent instead of `COM5` on Linux and macOS.

### 2. Flash CircuitPython

Erase the flash first. This deletes Guition's factory demo:

```
esptool --port COM5 erase-flash
esptool --port COM5 write-flash 0x0 firmware.bin
```

If esptool can't connect, hold **BOOT**, tap **RST**, release **BOOT**, and
try again. Tap **RST** when the flash finishes.

### 3. Copy the frame onto it

Connect the board's other USB-C port, the native USB port. A drive called
`CIRCUITPY` appears. From this repository, run:

```
python tools/deploy.py E:
```

`E:` stands for the `CIRCUITPY` drive (on Linux and macOS, use its mount
point). This copies `frame/` and the files in `circuitpy/` onto the drive.
No CircuitPython libraries are needed.

### 4. Set up the SD card

```
python tools/deploy.py E: --sd F:
```

`F:` is the SD card. This creates `photos/` and a commented `frame.toml` on
the card. Fill in `frame.toml`:

```toml
wifi_ssid = "Home"
wifi_password = "..."
web_password = "something long"   # empty turns the web page off
orientation = "landscape"         # or "portrait"
seconds_per_photo = 60
display_on = "07:00"
display_off = "22:30"
utc_offset_hours = -5             # standard time; US daylight saving is applied
panel = "auto"
```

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
  You can also watch the serial console on the native USB port.
- **No Wi-Fi.** The ESP32-C6 may have old factory firmware. See
  `docs/VIABILITY.md`.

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
| `frame/` | the application, copied to `CIRCUITPY/frame/` |
| `circuitpy/` | `code.py`, `boot.py` and `safemode.py` for the root of `CIRCUITPY` |
| `firmware/boards/` | CircuitPython board definitions, built by `.github/workflows/firmware.yml` |
| `hardware/` | the stand (OpenSCAD) |
| `tools/sim/`, `tools/simulate.py` | the whole frame on a desktop |
| `tools/tjpgd_host/` | CircuitPython's JPEG decoder (TJpgDec) built for the desktop |
| `tools/initseq.py` | converts panel init code into `frame/panels.py` |
| `tests/` | pytest suite |

## License

MIT; see `LICENSE`. `tools/tjpgd_host/tjpgd.c` and `tjpgd.h` are ChaN's
TJpgDec, under its own permissive license (see the file headers).
