"""Copy the frame onto a CIRCUITPY drive, and optionally set up an SD card.

  python tools/deploy.py E:                 # CIRCUITPY drive
  python tools/deploy.py E: --sd F:         # also create F:/photos and F:/frame.toml
  python tools/deploy.py E: --mpy           # precompile frame/ with mpy-cross

--mpy needs CircuitPython's mpy-cross matching the firmware version (the
firmware workflow builds one); it saves RAM at import, which this board has
plenty of, so plain .py is the default.
"""

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TOML_TEMPLATE = """\
# Photo frame settings. Lines starting with # are ignored.
wifi_ssid = ""
wifi_password = ""
# Password for the photo page on your home network (any user name works).
# Leave empty to turn the page off.
web_password = ""

seconds_per_photo = 60
shuffle = true
orientation = "landscape"   # or "portrait"
portrait_mode = "fit"       # photos that don't match the screen: "fit" or "fill"
brightness = 0.8

# Screen on and off times, local 24-hour clock. Equal times mean always on.
display_on = "07:00"
display_off = "22:00"
utc_offset_hours = -5       # standard time; -5 is US Eastern
dst = "us"                  # or "none"
ntp_server = "pool.ntp.org"

# Panel revision. "auto" picks from the firmware build; if the screen stays
# dark, set "v2" when the code on the back of the case is 2628 or higher,
# else "v1".
panel = "auto"
"""


def copy_tree(src, dst, mpy):
    os.makedirs(dst, exist_ok=True)
    keep = set()
    for name in sorted(os.listdir(src)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(src, name)
        if mpy and name != "__init__.py":
            out = name[:-3] + ".mpy"
            subprocess.run([mpy, "-o", os.path.join(dst, out), path], check=True)
        else:
            out = name
            shutil.copyfile(path, os.path.join(dst, out))
        keep.add(out)
    # Stale files would shadow new ones (a leftover .mpy wins over a .py).
    for name in os.listdir(dst):
        if name.endswith((".py", ".mpy")) and name not in keep:
            os.remove(os.path.join(dst, name))
    return sorted(keep)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("circuitpy", help="CIRCUITPY drive or folder")
    ap.add_argument("--sd", help="SD card drive or folder to prepare")
    ap.add_argument("--mpy", nargs="?", const="mpy-cross", help="path to mpy-cross")
    args = ap.parse_args()

    target = args.circuitpy
    if len(target) == 2 and target[1] == ":":
        target += "\\"
    if not os.path.isdir(target):
        sys.exit("not found: %s" % target)
    files = copy_tree(os.path.join(ROOT, "frame"), os.path.join(target, "frame"), args.mpy)
    for name in ("boot.py", "safemode.py", "code.py"):  # code.py last: it starts the frame
        shutil.copyfile(os.path.join(ROOT, "circuitpy", name), os.path.join(target, name))
    print("copied %d modules and code.py, boot.py, safemode.py to %s" % (len(files), target))

    if args.sd:
        sd = args.sd + ("\\" if len(args.sd) == 2 and args.sd[1] == ":" else "")
        os.makedirs(os.path.join(sd, "photos"), exist_ok=True)
        toml = os.path.join(sd, "frame.toml")
        if os.path.exists(toml):
            print("kept existing %s" % toml)
        else:
            with open(toml, "w", encoding="utf-8", newline="\n") as f:
                f.write(TOML_TEMPLATE)
            print("wrote %s: fill in wifi_ssid, wifi_password, web_password" % toml)


if __name__ == "__main__":
    main()
