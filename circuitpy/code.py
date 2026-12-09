# Photo frame entry point. CircuitPython runs this at power-up.
import supervisor

# Copying files onto CIRCUITPY must not restart the slideshow.
supervisor.runtime.autoreload = False

import time  # noqa: E402

import microcontroller  # noqa: E402

try:
    from frame.app import App
    from frame.hardware import Hardware
    from frame.log import Log

    log = Log()
    app = App(Hardware(), log)
    app.start()
    app.run()
except Exception as e:  # last resort: log what we can, then start over
    import traceback

    text = "".join(traceback.format_exception(e))
    print(text)
    try:
        with open("/sd/frame.log", "a") as f:
            f.write("fatal: " + text + "\n")
    except Exception:
        pass
    time.sleep(10)
    microcontroller.reset()
