"""Copy the frame onto a CIRCUITPY drive, and its settings file onto an SD card.

  python tools/deploy.py E:            # CIRCUITPY drive
  python tools/deploy.py E: --sd F:    # also the SD card

Copies everything in circuitpy/ to E:/, as it is laid out there. With --sd,
copies sd/frame.toml to F:/ unless one is already there, with the clock
settings taken from this computer. The frame makes photos/ itself.
"""

import argparse
import calendar
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "circuitpy")
# Appended, not prepended: circuitpy/code.py would shadow the standard library's code module.
sys.path.append(SOURCE)
from frame import schedule  # noqa: E402


def deploy(target):
    """Mirror circuitpy/ onto the drive, leaving anything else on it alone."""
    names = sorted(n for n in os.listdir(SOURCE) if n != "__pycache__")
    # code.py last: with auto-reload on, writing it restarts the board.
    names.sort(key=lambda n: n == "code.py")
    for name in names:
        src, dst = os.path.join(SOURCE, name), os.path.join(target, name)
        if os.path.isdir(src):
            # The code is replaced whole, so a module deleted here can't linger
            # on the board. Other folders may hold the user's own files.
            if name == "frame" and os.path.isdir(dst):
                shutil.rmtree(dst)
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
        else:
            shutil.copyfile(src, dst)
    return names


def host_clock(std_offset, isdst, year):
    """The dst setting that matches this computer's time zone over `year`.

    The frame only knows the US rule, so rather than guess from a zone name,
    compare the host's DST flag with that rule at noon UTC on every day.
    Returns "us", "none", or None when the host follows some other rule.
    """
    start = calendar.timegm((year, 1, 1, 12, 0, 0))
    days = range(366 if calendar.isleap(year) else 365)
    host = [bool(isdst(start + d * 86400)) for d in days]
    if not any(host):
        return "none"
    if all(h == schedule.us_dst_active(start + d * 86400, std_offset) for d, h in zip(days, host)):
        return "us"
    return None


def settings_for_host(template):
    std = -time.timezone
    dst = host_clock(std, lambda t: time.localtime(t).tm_isdst > 0, time.gmtime().tm_year)
    note = None
    if dst is None:
        dst = "none"
        note = ("this computer's daylight saving rules aren't the US ones, which are the "
                "only ones the frame knows; dst is \"none\", so its clock runs standard time")
    text = template.replace("utc_offset_hours = -5", "utc_offset_hours = %g" % (std / 3600.0), 1)
    text = text.replace('dst = "us"', 'dst = "%s"' % dst, 1)
    return text, std / 3600.0, dst, note


def deploy_sd(sd):
    dest = os.path.join(sd, "frame.toml")
    if os.path.exists(dest):
        return "kept the existing %s" % dest
    with open(os.path.join(ROOT, "sd", "frame.toml"), encoding="utf-8") as f:
        text, hours, dst, note = settings_for_host(f.read())
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    msg = "wrote %s with utc_offset_hours = %g, dst = \"%s\"; fill in the Wi-Fi and web_password" % (
        dest, hours, dst)
    return msg + ("\nnote: " + note if note else "")


def drive(path):
    return path + "\\" if len(path) == 2 and path[1] == ":" else path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("circuitpy", help="CIRCUITPY drive or folder")
    ap.add_argument("--sd", help="SD card drive or folder")
    args = ap.parse_args()
    for path in [args.circuitpy] + ([args.sd] if args.sd else []):
        if not os.path.isdir(drive(path)):
            sys.exit("not found: %s" % path)
    names = deploy(drive(args.circuitpy))
    print("copied %s to %s" % (", ".join(names), args.circuitpy))
    if args.sd:
        print(deploy_sd(drive(args.sd)))


if __name__ == "__main__":
    main()
