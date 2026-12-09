# PhotoFrame

A gift photo frame on the Guition JC8012P4A1 (ESP32-P4 + ESP32-C6, 10.1"
800x1280 MIPI-DSI, microSD), running CircuitPython. No cloud: photos live on
the SD card and are managed from a password-protected page on the home
network. See PhotoFrame.md for the brief and docs/VIABILITY.md for what has
been checked before buying hardware.

## Layout

| Path | What |
| --- | --- |
| `frame/` | the application, copied to `CIRCUITPY/frame/` |
| `circuitpy/` | `code.py`, `boot.py`, `safemode.py` for the root of `CIRCUITPY` |
| `firmware/boards/` | CircuitPython board definitions (Wi-Fi needs a custom build) |
| `.github/workflows/firmware.yml` | builds both board variants on GitHub Actions |
| `tools/tjpgd_host/` | CircuitPython's own JPEG decoder (TJpgDec) built for the desktop |
| `tools/sim/`, `tools/simulate.py` | the whole frame on the desktop |
| `tools/initseq.py` | turns vendor/ESPHome panel init code into `frame/panels.py` |
| `tests/` | pytest suite; most of it runs the real modules |

## Desktop

```
python -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python tools\tjpgd_host\build.py
.venv\Scripts\python -m pytest
```

See what the panel will show for a folder of photos (with a Lanczos
reference rendering and PSNR beside each):

```
.venv\Scripts\python -m tools.simulate render C:\some\photos out
```

Run the frame in real time against a folder laid out like the SD card
(`photos/`, `frame.toml`); the screen is written to `screen.png` and the web
UI is on http://127.0.0.1:8080/ (localhost only, NTP stays offline):

```
.venv\Scripts\python -m tools.simulate run C:\some\sd
```

## Device

1. Build the firmware: run the "firmware" workflow (Actions tab) and flash
   `firmware.bin` for `guition_jc8012p4a1`, or the `_rev3` build if the
   chip reports revision 3.x. Stock CircuitPython for the P4 has no Wi-Fi.
2. Copy `frame/` and the files in `circuitpy/` to `CIRCUITPY`, and
   `adafruit_display_text` into `CIRCUITPY/lib/` (`circup install
   adafruit_display_text`).
3. On the SD card: `photos/` and `frame.toml`, for example

   ```toml
   wifi_ssid = "Home"
   wifi_password = "..."
   web_password = "something long"
   panel = "v2"            # "v1" for older panels; rear-case code 2628+ is v2
   orientation = "landscape"
   utc_offset_hours = -5   # standard time; US daylight saving is applied
   seconds_per_photo = 60
   display_on = "07:00"
   display_off = "22:30"
   ```

Leave `CIRCUITPY_WIFI_SSID` and `CIRCUITPY_WEB_API_PASSWORD` out of
`settings.toml`: the CircuitPython web workflow would otherwise open a second,
unrelated web server.
