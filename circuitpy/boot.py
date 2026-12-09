# Runs once at power-up, before USB is set up.
# The BLE workflow is off (and this board has no native BLE). The web workflow
# stays off because settings.toml must not set CIRCUITPY_WIFI_SSID or
# CIRCUITPY_WEB_API_PASSWORD. Nothing here makes CIRCUITPY writable to code.
import supervisor

if hasattr(supervisor, "disable_ble_workflow"):
    supervisor.disable_ble_workflow()
