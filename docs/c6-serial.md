# Flashing the ESP32-C6 through CN5

The README's updater is the easy way to replace the firmware on the ESP32-C6.
This way needs a 3.3 V USB-serial adapter (CP2102, CH340, FT232 or similar)
and jumper wires, but it works whatever state the C6 is in, and it's the only
way to back up Guition's firmware.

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

1. Back up the ESP32-P4 (step 2 in the README), then erase it with
   `esptool --port COM5 erase-flash`. The P4 also drives the C6's reset line,
   and whatever it runs would interfere. This also erases `CIRCUITPY`.
2. Power the board from any of its USB ports. Connect GND, TX and RX as
   above. Connect pin 5 to GND.
3. Touch pin 6 to GND and release it. The C6 is now waiting for esptool.
4. Back up Guition's C6 firmware, using the adapter's port:

   ```
   esptool --chip esp32c6 --port COM7 --before no-reset read-flash 0 ALL c6-factory.bin
   ```

5. Download `esp32c6-hosted` from the same page as the other firmware (step 1 in
   the README), unzip it and flash it:

   ```
   esptool --chip esp32c6 --port COM7 --before no-reset write-flash 0x0 esp32c6-hosted.bin
   ```

6. Disconnect pin 5, then touch pin 6 to GND once more so the new firmware
   starts. Disconnect the adapter and carry on with step 4 in the README.

The factory demo expects the factory C6 firmware, so restore `c6-factory.bin`
the same way if you put `p4-factory.bin` back.
