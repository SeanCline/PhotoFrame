"""Log to the serial console and to a small rotating file on the SD card.

The file is limited to about MAX_BYTES across frame.log and frame.log.1, so
the card never fills with logs. Logging never raises: a failing card must
not stop the slideshow.
"""

import os

MAX_BYTES = 256 * 1024


class Log:
    def __init__(self, clock_text=None, console=print):
        self.path = None
        self.size = 0
        self.clock_text = clock_text or (lambda: "")
        self.console = console

    def attach(self, path):
        """Start writing to path (call once the card is mounted)."""
        self.path = path
        try:
            self.size = os.stat(path)[6]
        except OSError:
            self.size = 0

    def detach(self):
        """Console only. Without the card, /sd is a folder on CIRCUITPY."""
        self.path = None

    def __call__(self, msg):
        line = "%s %s" % (self.clock_text(), msg)
        try:
            self.console(line)
        except Exception:
            pass
        if self.path is None:
            return
        try:
            if self.size > MAX_BYTES // 2:
                old = self.path + ".1"
                try:
                    os.remove(old)
                except OSError:
                    pass
                os.rename(self.path, old)
                self.size = 0
            with open(self.path, "a") as f:
                f.write(line + "\n")
            self.size += len(line) + 1
        except Exception:
            pass
