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

- A Guition JC8012P4A1 board with an ESP32-P4 of chip revision **v3.x** (v3.1
  or later). Boards with older chips can't run this firmware. Step 1 shows how
  to check, and the seller may be able to tell you before you buy.
- A microSD card, FAT32-formatted.
- Python 3 on a computer, with `pip install esptool`.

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
| `guition_jc8012p4a1_rev3` | CircuitPython 11.0.1 for the ESP32-P4 |
| `c6_updater_rev3` | installs the Wi-Fi firmware on the ESP32-C6 |
| `esp32c6-hosted` | the Wi-Fi firmware by itself (ESP-Hosted 2.12.13), for [flashing it over serial](docs/c6-serial.md) |

To check the chip revision, connect the board's USB-serial port (the one that
shows up as a CH340 serial device) and run:

```
esptool --port COM5 chip-id
```

Look for `Chip type: ESP32-P4 (revision v3.1)` or similar in the output. If it
says v1.x, stop here: this firmware won't start on it. The code on the back of
the case, and "v1" or "v2" in a listing, are about the screen, not the chip.
Use `/dev/ttyUSB0` or the equivalent instead of `COM5` on Linux and macOS.

### 2. Back up the ESP32-P4

Save Guition's factory demo first, so it can go back on later. This reads
the whole flash, which takes a few minutes:

```
esptool --port COM5 --baud 921600 read-flash 0 ALL p4-factory.bin
```

If it fails partway, run it again without `--baud 921600`. It's slower, but
some v3.x chips have trouble switching speed.

To put the demo back later: `esptool --port COM5 write-flash 0x0 p4-factory.bin`.

### 3. Flash the ESP32-C6

The ESP32-P4 has no radio. Wi-Fi goes through the ESP32-C6, which runs
Espressif's ESP-Hosted firmware. CircuitPython's driver has to match the
version on the C6. Boards have shipped with 2.3.2, which is too old to
connect, so replace it with the one built alongside the CircuitPython
firmware.

The updater is a program for the ESP32-P4 that does this over the board's own
wiring. This erases everything on the ESP32-P4 first:

```
esptool --port COM5 write-flash --erase-all 0x0 c6-updater.bin
```

Then open the same port in a serial terminal at 115200 baud. The update takes
a minute or two and restarts the board once. Keep the power on until this
appears, then go on to step 4:

```
*** DONE: the C6 runs ESP-Hosted 2.12.13. Now flash CircuitPython to the ESP32-P4. ***
```

This only has to be done once. It also works on a board that already runs the
frame: leave out `--erase-all`, then flash CircuitPython again. The files on
`CIRCUITPY` stay.

Guition's C6 firmware can't be read back this way. To back it up first, or if
the updater can't reach the C6, see [`docs/c6-serial.md`](docs/c6-serial.md).

### 4. Flash CircuitPython to the ESP32-P4

```
esptool --port COM5 write-flash 0x0 firmware.bin
```

Tap **RST** when it finishes.

### 5. Copy the files

1. Copy [`sd/frame.toml`](sd/frame.toml) to the SD card and edit it there.
   Fill in the Wi-Fi details and `web_password`, and check
   `utc_offset_hours` and `dst`.
2. Put the card in the frame and connect the high-speed USB port. A drive
   called `CIRCUITPY` appears. Copy everything inside this repository's
   `circuitpy/` folder onto it.
3. Tap **RST**.

With no photos on the card, the screen shows the address of the photo page.
Sign in with any user name and `web_password`, or copy photos over USB.

To update the frame later, repeat steps 2 and 3.

Leave `CIRCUITPY_WIFI_SSID` and `CIRCUITPY_WEB_API_PASSWORD` out of
CircuitPython's `settings.toml`. If they are set, CircuitPython opens its
own web workflow server as well.

## Using the card over USB

Connect the high-speed USB port to a computer. After a few seconds the SD card
appears as a second drive, next to `CIRCUITPY`. Put JPEGs in its `photos`
folder, or edit `frame.toml`, then **eject the drive**. The frame shows the new
photos within a few seconds. Changes to `frame.toml` need a tap on **RST**.

Only one side can write to the card without damaging it. While the computer
has the drive, the slideshow goes on, but the photo page can't add or delete
photos and nothing is written to `frame.log`. After you eject it, the drive
comes back read-only; unplug the cable and plug it in again to make more
changes. Pulling the cable or tapping **RST** without ejecting can lose files,
as with any USB drive.

## Settings

Everything in `frame.toml` takes effect at the next start.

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
| `ntp_server` | `"pool.ntp.org"` | where the clock is set from; a list such as `["192.168.1.1", "pool.ntp.org"]` is tried in order (up to 5) |
| `panel` | `"auto"` | screen revision; see below |

With `order = "date"`, the frame uses the date the photo was taken, which
cameras save inside the file. If there isn't one, it uses a date in the file
name, such as `PXL_20260307_161103.jpg`, and then the file's own date.
Reading the dates makes startup slower; `frame.log` says by how much.
Older cards may have `shuffle` instead: `true` means `"random"` and `false`
means `"name"`.

## If something is wrong

- **Black screen.** The panel came in two versions. `panel = "auto"` picks
  `v2`. If the screen stays dark and the code on the back of the case is lower
  than 2628, set `panel = "v1"`.
- **The photo page says a computer is using the card.** Eject the card's
  drive on that computer, or restart the frame.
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
.venv/Scripts/python -m tools.simulate path/to/sd   # screen.png + http://127.0.0.1:8080/
```

| Path | Contents |
| --- | --- |
| `circuitpy/` | what goes on `CIRCUITPY`: `code.py`, `safemode.py`, the application in `frame/`, and `sd/`, where the card is mounted |
| `firmware/boards/` | CircuitPython board definitions, built by `.github/workflows/firmware.yml`; only `_rev3` is built |
| `firmware/patches/` | fixes to CircuitPython and ESP-IDF that the build applies |
| `firmware/c6_updater/` | the ESP32-P4 program that updates the ESP32-C6, built by the same workflow |
| `hardware/` | the stand (OpenSCAD) |
| `tools/sim/`, `tools/simulate.py` | the whole frame on a desktop |
| `tools/tjpgd_host/` | CircuitPython's JPEG decoder (TJpgDec) built for the desktop |
| `tools/wifi_test.py` | checks the Wi-Fi chip and connection on the board |
| `tests/` | pytest suite |

## License

MIT; see `LICENSE`. `tools/tjpgd_host/tjpgd.c` and `tjpgd.h` are ChaN's
TJpgDec, under its own permissive license (see the file headers).
