# Guition JC8012P4A1: ESP32-P4 (chip revision v3.x) + ESP32-C6, 10.1" 800x1280 DSI.
# Private build for the photo frame; the USB IDs are the ESP32-P4-Function-EV's.
USB_VID = 0x303A
USB_PID = 0x7014
USB_PRODUCT = "JC8012P4A1 Photo Frame"
USB_MANUFACTURER = "Guition"

IDF_TARGET = esp32p4

# The native USB-C port is wired to the high-speed PHY.
CIRCUITPY_USB_DEVICE_INSTANCE = HIGH_SPEED_INSTANCE

CIRCUITPY_ESP_FLASH_SIZE = 16MB
CIRCUITPY_ESP_FLASH_MODE = qio
CIRCUITPY_ESP_FLASH_FREQ = 80m

CIRCUITPY_ESP_PSRAM_SIZE = 32MB
CIRCUITPY_ESP_PSRAM_MODE = hpi
CIRCUITPY_ESP_PSRAM_FREQ = 200m

# Wi-Fi through the on-board C6 over SDIO. Stock P4 builds leave this off,
# which is why this board needs its own build.
CIRCUITPY_ESP_HOSTED = 1

CIRCUITPY_ESP32P4_REV = 3

# No Ethernet PHY, camera or USB video on this board.
CIRCUITPY_MII = 0
CIRCUITPY_MIPICSI = 0
CIRCUITPY_VIDEOCORE = 0
CIRCUITPY_USB_VIDEO = 0

# mdns on Espressif requires the wifi-based ESP-IDF mdns component
CIRCUITPY_MDNS = 0
