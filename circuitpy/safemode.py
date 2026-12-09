# CircuitPython runs this instead of code.py after a watchdog reset, brownout,
# hard fault or similar. Safe mode would leave an unattended frame dark until
# someone unplugs it, so restart into the slideshow. Safe mode the user asked
# for (holding BOOT at power-up) is kept for maintenance.
import time

import microcontroller
import supervisor

if supervisor.runtime.safe_mode_reason != supervisor.SafeModeReason.USER:
    print("safe mode:", supervisor.runtime.safe_mode_reason, "- restarting in 10 s")
    time.sleep(10)  # slows a reset loop down enough to read the console
    microcontroller.reset()
