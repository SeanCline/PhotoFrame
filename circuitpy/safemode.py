# CircuitPython runs this instead of code.py after a watchdog reset, brownout,
# hard fault or similar. Safe mode would leave an unattended frame dark until
# someone unplugs it, so restart into the slideshow. Safe mode the user asked
# for (pressing BOOT just after reset) is kept for maintenance.
#
# But a crash that happens on every start would loop forever, and a board in
# that loop never stays up long enough to show CIRCUITPY. So after LIMIT
# crashes in a row, stay in safe mode, where code.py doesn't run and the drive
# appears. The count lives in nvm; frame/hardware.py clears it once the frame
# has run for a while.
import time

import microcontroller
import supervisor

LIMIT = 3

reason = supervisor.runtime.safe_mode_reason
if reason != supervisor.SafeModeReason.USER:
    nvm = getattr(microcontroller, "nvm", None)
    crashes = 0 if nvm is None or nvm[0] == 0xFF else nvm[0]  # 0xFF: never written
    crashes = min(crashes + 1, 254)
    if nvm is not None:
        nvm[0] = crashes
    if nvm is not None and crashes >= LIMIT:
        print("safe mode:", reason, "- %d crashes in a row, so staying in safe mode."
              " Fix the cause, then reset." % crashes)
    else:
        print("safe mode:", reason, "- restarting in 10 s")
        time.sleep(10)  # slows a reset loop down enough to read the console
        microcontroller.reset()
