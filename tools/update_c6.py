"""Update the ESP32-C6's Wi-Fi firmware over the board's own wiring.

Copy esp32c6-hosted-ota.bin (from the Firmware workflow's esp32c6-hosted
artifact) to the CIRCUITPY drive, press Stop in Thonny, then run this on the
board. Keep the power on until it says it's done. It needs this repository's
CircuitPython build, which adds the espidf.hosted_ota functions.
"""

import os
import struct
import time

import espidf
import microcontroller

FILE = "/esp32c6-hosted-ota.bin"
CHUNK = 1400  # the firmware accepts up to 1500

APP_MAGIC = 0xE9
APP_DESC_MAGIC = 0xABCD5432
ESP32_C6 = 13


def text(raw):
    return bytes(raw).split(b"\0")[0].decode()


def check(head):
    """The image's version, or an error if the C6 couldn't run it."""
    if len(head) < 112 or head[0] != APP_MAGIC:
        raise ValueError("%s is not ESP32 firmware" % FILE)
    if struct.unpack_from("<H", head, 12)[0] != ESP32_C6:
        raise ValueError("%s is for another chip, not the ESP32-C6" % FILE)
    # esp32c6-hosted.bin starts with a bootloader, which looks alike up to here.
    if struct.unpack_from("<I", head, 32)[0] != APP_DESC_MAGIC:
        raise ValueError("%s is not an update image; use esp32c6-hosted-ota.bin" % FILE)
    if text(head[80:112]) != "network_adapter":
        raise ValueError("%s is not ESP-Hosted" % FILE)
    return text(head[48:80])


def main():
    if not hasattr(espidf, "hosted_ota_begin"):
        raise RuntimeError("This CircuitPython can't update the C6; flash the latest firmware.bin")
    microcontroller.watchdog.mode = None  # the frame's, if it is still armed

    size = os.stat(FILE)[6]
    with open(FILE, "rb") as f:
        version = check(f.read(112))
        f.seek(0)

        import wifi  # starts the link to the C6

        print("C6 firmware now:", wifi.radio.version)
        print("updating to:     ESP-Hosted %s, %d bytes" % (version, size))
        print("erasing (takes several seconds) ...")
        espidf.hosted_ota_begin()

        sent, shown = 0, -1
        while True:
            data = f.read(CHUNK)
            if not data:
                break
            espidf.hosted_ota_write(data)
            sent += len(data)
            if sent * 10 // size != shown:
                shown = sent * 10 // size
                print("sent %d%%" % (shown * 10))
    if sent != size:
        raise RuntimeError("only read %d of %d bytes" % (sent, size))
    espidf.hosted_ota_end()
    # The C6 restarts itself about 5 s after that.
    time.sleep(6)
    print("done. Unplug the board and plug it back in.")


if __name__ == "__main__":
    main()
