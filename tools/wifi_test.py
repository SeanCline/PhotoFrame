"""Check the Wi-Fi chip and connection from Thonny, using the card's settings.

Press Stop first so the frame isn't running, then run this on the board.
Prints nothing private: not the network's name, its password or anyone else's.
"""

import time

import microcontroller

from frame import config
from frame.hardware import Hardware

microcontroller.watchdog.mode = None  # the frame's, if it is still armed
cfg, problems = config.load(Hardware().mount_sd() + "/frame.toml")
print("settings: ssid %d characters, password %d characters, %d problems"
      % (len(cfg.wifi_ssid), len(cfg.wifi_password), len(problems)))

import wifi  # noqa: E402  (this is what starts the ESP32-C6)

radio = wifi.radio
print("C6 firmware:", radio.version)
print("MAC:", "ok" if any(radio.mac_address) else "all zeros")

count, best = 0, None
for net in radio.start_scanning_networks():
    count += 1
    if net.ssid == cfg.wifi_ssid and (best is None or net.rssi > best.rssi):
        best = net
radio.stop_scanning_networks()
print("scan: %d networks" % count)
if best is None:
    print("scan: yours was not seen")
else:
    print("scan: yours is on channel %d, signal %d dBm, security %s"
          % (best.channel, best.rssi, best.authmode))

# More than one try: with ESP-Hosted, CircuitPython's alternate connects can fail.
for attempt in range(1, 5):
    start = time.monotonic()
    try:
        radio.connect(cfg.wifi_ssid, cfg.wifi_password, timeout=20)
        print("try %d: connected after %.1f s, address %s"
              % (attempt, time.monotonic() - start, radio.ipv4_address))
        break
    except Exception as e:
        print("try %d: %s: %s after %.1f s" % (attempt, type(e).__name__, e, time.monotonic() - start))
    time.sleep(2)
