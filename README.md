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

- A Guition JC8012P4A1 board whose ESP32-P4 chip is revision **v3.1 or later**.
  Older chips can't run this firmware. Step 2 shows how to check.
- A microSD card, formatted as FAT32.
- A USB-C cable, and a computer with Python 3.

## Installing

The board has three USB-C ports. You need two of them:

- **Serial port:** shows up on the computer as `USB-SERIAL CH340`. Use it for
  steps 2 to 4.
- **High-speed port:** shows up as a drive called `CIRCUITPY`, but only after
  step 4. Use it for step 5.

If you see `USB JTAG/serial debug unit`, that's the third port. Try another.

The commands below use `COM5`. Replace it with your serial port: Device
Manager lists it on Windows, and on Linux it's usually `/dev/ttyUSB0`.

### 1. Download the firmware

Sign in to GitHub and open the latest successful run of the
[Firmware workflow](https://github.com/SeanCline/PhotoFrame/actions/workflows/firmware.yml).
Download these two files from the bottom of the page, and **unzip them**:

- `c6_updater_rev3` contains `c6-updater.bin`, which updates the Wi-Fi chip.
- `guition_jc8012p4a1_rev3` contains `firmware.bin`, which is CircuitPython.

GitHub deletes these files after 90 days. If they're gone, fork this repository
and run the workflow from your fork's Actions tab.

Then install the flashing tool:

```
pip install esptool
```

### 2. Check the chip and back it up

Connect the serial port and run:

```
esptool --port COM5 chip-id
```

Look for `ESP32-P4 (revision v3.1)` or higher. If it says v1.x, stop here. (A
"v1" or "v2" in the seller's listing is the screen version, not the chip.)

Next, save the factory software in case you ever want it back. This takes a few
minutes:

```
esptool --port COM5 read-flash 0 ALL p4-factory.bin
```

### 3. Update the Wi-Fi chip

Wi-Fi runs on a second chip, an ESP32-C6. Its factory firmware is too old to
connect, so this step updates it. It erases the ESP32-P4, so finish the backup
first.

```
esptool --port COM5 write-flash --erase-all 0x0 c6-updater.bin
```

Open the same port in a serial terminal at 115200 baud and wait a minute or two
for this message. Don't unplug the board before it appears.

```
*** DONE: the C6 runs ESP-Hosted 2.12.13. Now flash CircuitPython to the ESP32-P4. ***
```

Close the terminal before the next step. You only need to do this step once.

If the update fails, or you want to back up the Wi-Fi chip first, see
[`docs/c6-serial.md`](docs/c6-serial.md).

### 4. Install CircuitPython

```
esptool --port COM5 write-flash 0x0 firmware.bin
```

Unplug the board when it finishes.

### 5. Copy the files

1. Copy [`sd/frame.toml`](sd/frame.toml) to the SD card. Open it in a text
   editor and set your Wi-Fi details, a `web_password` and your time zone.
2. Put the card in the board and connect the high-speed port. The `CIRCUITPY`
   drive appears.
3. Copy everything inside this repository's `circuitpy/` folder to that drive.
4. Unplug the board and plug it back in, or tap **RST**.

The screen now shows the address of the photo page. Open it in a browser and
sign in with your `web_password` and any user name. You can also
[copy photos over USB](#using-the-card-over-usb).

### Updating

To update the frame's code, copy the `circuitpy/` folder again and restart the
board. To update CircuitPython, repeat step 4; your files stay in place.

### If flashing doesn't work

- **esptool can't connect.** Close any program using the serial port. If that
  doesn't help, hold **BOOT**, tap **RST**, release **BOOT** and try again. The
  buttons are on the circuit board and may be hidden by the case.
- **Putting the factory software back.** Run
  `esptool --port COM5 write-flash 0x0 p4-factory.bin`.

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

Don't set `CIRCUITPY_WIFI_SSID` or `CIRCUITPY_WEB_API_PASSWORD` in
CircuitPython's own `settings.toml`. They start a second web server.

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
  firmware, update it: do step 3 without `--erase-all`, which keeps your
  files, then step 4. If the frame connects but can't be reached,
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
