# Viability before buying the board

Status as of 2026-12-08, against CircuitPython main at fa2b6eb. Everything
below was checked from source, schematics, real Pixel 10 photos and the
desktop simulator. Nothing has run on the board yet.

## Settled without hardware

| Question | Finding | How it was checked |
| --- | --- | --- |
| Can CircuitPython drive the panel? | Yes. `mipidsi` exists for the P4, powers the DSI PHY from LDO3 and takes an init sequence, timings and pixel clock. It does not pulse panel reset, so `circuitpy/frame/hardware.py` does that on GPIO27. | CircuitPython source |
| Panel init and timings | Two panel revisions are known (v1 60 MHz / 1 Gbps; v2 "new panel", rear-case code 2628+, 70 MHz / 840 Mbps). Both are converted into `circuitpy/frame/panels.py`, with the JD9365 page switching handled. | ESPHome's Guition model, espframe (as a reference only), `tools/initseq.py` |
| Will it decode Pixel 10 photos? | Yes. CircuitPython's `jpegio` uses TJpgDec with a 3500-byte workspace. Nine real Pixel 10 / 10 Pro / 10 Pro XL photos (including Ultra HDR with a gain map, portrait and a 16512x2656 panorama) pass the same C decoder built for the desktop. | `tests/test_tjpgd_oracle.py`, `tools/tjpgd_host` |
| Rotation, fit/fill, panoramas | Handled by scaled decode into an 8 MB scratch bitmap, then `bitmaptools.rotozoom`. A port of rotozoom's C code shows every EXIF orientation upright and centred. | `tests/test_app.py`, `tools/simulate.py render` |
| Picture quality | Good at panel resolution (try `tools/simulate.py render`). Nearest-neighbour scaling aliases fine detail a little. Decoding a size smaller and upscaling was measured and is no better. | PSNR against a Lanczos reference: 21-38 dB |
| Uploads of 3-10 MB photos | The Adafruit HTTP server cannot take them (it builds the body by copying, and authenticates only after the body arrives). A small server in `circuitpy/frame/httpd.py` streams to the card, checks the password before reading the body and writes atomically. | `tests/test_web.py` over real sockets |
| Pins and parts | Matched against the schematic: SD on 39-44 (powered from LDO4, which the board file now enables), backlight EN GPIO23, RX8025T RTC on I2C 7/8 (0x32), native USB for CIRCUITPY, BOOT on 35. | Unofficial Guition repository (schematics) |
| Firmware features and memory | Every module used (`mipidsi`, `jpegio`, `sdioio`, `framebufferio`, `pwmio`, `watchdog`) is enabled for the P4. The frame needs about 14 MB of the 32 MB PSRAM, and CircuitPython's heap and the DSI framebuffer share it. All code compiles with mpy-cross. | CircuitPython `mpconfigport.mk` and `port.c` |
| Unattended operation | Watchdog, card-missing wait, bad-photo skipping, config errors that fall back to defaults, offline running, a night schedule with US daylight saving, and restart out of safe mode after a crash. | Simulator tests |

## Open risks, roughly in order

1. **Wi-Fi needs a custom CircuitPython build.** ESP-Hosted Wi-Fi works in
   CircuitPython on Adafruit's Metro ESP32-P4, the one P4 board built with
   it on ([issue #11682](https://github.com/adafruit/circuitpython/issues/11682)).
   The Metro firmware can't be used here because its C6 is on different
   pins. `firmware/boards/` has the same settings with this board's pins,
   and a GitHub Actions workflow builds them, but no build has run yet.
   Without Wi-Fi the frame still works from the SD card.
2. **ESP32-C6 co-processor firmware.** The Metro ships with esp-hosted
   2.12.11 on its C6 and works with CircuitPython's 2.12.x host. If
   Guition's factory C6 firmware is much older, the C6 needs reflashing
   (ESPHome's `esp32_hosted` update, or esp-hosted's own OTA). That's about
   an hour of work, not a blocker. The same issue reports that Wi-Fi power
   save makes the C6 miss broadcast and ARP frames, so devices on the
   network can't reliably reach the board. The frame turns power save off.
3. **Decode time.** TJpgDec runs in software on files read from the card.
   It is estimated at 5-10 s for a 12 MP original. The upload page now
   shrinks photos in the browser first (short side 1280 px), which cuts
   that to an estimated 1-2 s. Checked in headless Edge: Pixel photos
   come out about 0.6 MB, pass the decoder's checks and are stored upright.
   Originals copied straight onto the card still work, just slower.
4. **Backlight dimming.** `mipidsi` would drive the backlight at 50 kHz,
   which the MP3202 may not dim at. The code drives GPIO23 itself at 1 kHz,
   as espframe does.
5. **Which panel and chip revision.** The chip revision (esptool shows v1.x
   or v3.x) decides the firmware build; the two aren't binary compatible.
   The Python code is the same for both. `panel = "auto"` assumes the v2
   panel on v3.x chips and v1 otherwise; the rear-case code (2628 or higher
   is v2) settles it if the screen stays dark.
6. **RTC battery.** The CR1220 holder may arrive empty. Without a battery
   the frame needs NTP after each power cut to run the schedule (it stays
   lit until then).
7. **JPEGs with three quantisation tables at 4:2:0** cannot be decoded by
   TJpgDec with this workspace. Pixel photos use two, and such files are
   skipped and logged, not fatal.

## Verdict

Worth the $65. Nothing found blocks the design. The remaining risks (1 and
2) are build and flashing work that has a known way through. The slideshow
itself (card, decode, rotation, schedule) needs no Wi-Fi at all.

## First hour with the board

1. Flash stock CircuitPython for the Function-EV P4 and note the chip
   revision.
2. Copy `circuitpy/frame/` and `circuitpy/` across. With `panel` set and no Wi-Fi,
   check the picture, orientation and dimming.
3. Flash the custom build. Check `wifi.radio` connects; if it doesn't,
   update the C6.
4. Upload from a phone, set the schedule, and leave it running overnight.
