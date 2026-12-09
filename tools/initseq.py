"""Convert a panel init sequence into CircuitPython mipidsi bytes.

Accepts the register lists in the forms they are published in:
  espframe device.yaml   - [0xE0, 0x00]        - delay 120ms
  ESPHome model (.py)    (0xE0, 0x00),         delay(120)
  vendor .txt            REGW 0xE0,0x00 / {0xE0,1,{0x00}} / DELAY 120 / Delay(120)
Every line with hex bytes becomes one command (first byte = command, rest =
parameters); a line mentioning delay with a number becomes a pause after the
previous command. Only the init_sequence block of a YAML file is read.

Output is the mipidsi.Display init_sequence format (the busdisplay format):
  cmd, len | 0x80 if a delay follows, params..., [delay_ms]
mipidsi sends DISPON (0x29) itself after video starts, so a trailing 0x29 is
dropped; COLMOD, MADCTL and SLPOUT are appended when missing, as ESPHome
does. Commands are page-aware: JD9365 pages (E0 nn) reuse DCS numbers as
panel registers, and only page 0 is treated as DCS.

Usage: python tools/initseq.py SOURCE [--name NAME]   (prints a Python literal)
"""

import re
import sys

COLMOD, MADCTL, SLPOUT, DISPON = 0x3A, 0x36, 0x11, 0x29
_HEX = re.compile(r"0[xX]([0-9A-Fa-f]{1,2})\b")
_DELAY = re.compile(r"delay\D{0,3}(\d+)", re.IGNORECASE)
# {cmd, count, {params}} as in Espressif/vendor C tables; count may be decimal.
_BRACED = re.compile(r"\{\s*(0[xX][0-9A-Fa-f]+)\s*,\s*(\w+)\s*,\s*\{([^}]*)\}")


def _yaml_block(text):
    # Only the display's init_sequence list: espframe YAML has other lists.
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith("init_sequence:"):
            indent = len(line) - len(line.lstrip())
            out = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= indent:
                    break
                out.append(nxt)
            return out
    return lines


def parse(text, yaml=False):
    """Returns [(cmd, params(bytes), delay_ms)]."""
    lines = _yaml_block(text) if yaml else text.splitlines()
    cmds = []
    for line in lines:
        code = line.split("#", 1)[0].split("//", 1)[0]
        d = _DELAY.search(code)
        if d and not _HEX.search(code):
            if not cmds:
                raise ValueError("delay before first command")
            cmd, params, delay = cmds[-1]
            cmds[-1] = (cmd, params, delay + int(d.group(1)))
            continue
        braced = _BRACED.search(code)
        if braced:
            params = [int(h, 16) for h in _HEX.findall(braced.group(3))]
            if int(braced.group(2), 0) != len(params):
                raise ValueError("count does not match parameters: " + line.strip())
            cmds.append((int(braced.group(1), 16), bytes(params), 0))
            continue
        vals = [int(h, 16) for h in _HEX.findall(code)]
        if vals:
            cmds.append((vals[0], bytes(vals[1:]), 0))
    return cmds


PAGE_SELECT = 0xE0


def _pages(cmds):
    # JD9365 sequences switch register pages with E0 nn. Only page 0 holds
    # the standard DCS commands: on other pages 0x11, 0x29, 0x36 and 0x3A
    # are panel registers and must be left alone.
    page = 0
    for cmd, params, delay in cmds:
        yield page, (cmd, params, delay)
        if cmd == PAGE_SELECT and params:
            page = params[0]


def finish(cmds, colmod=0x55, madctl=0x00):
    """Make the list complete for mipidsi: COLMOD/MADCTL/SLPOUT present on
    page 0, no DISPON (mipidsi sends it once video runs)."""
    body, tail = [], []
    have = set()
    last_page = 0
    for page, c in _pages(cmds):
        dcs = page == 0
        if dcs and c[0] == DISPON:
            continue
        if dcs and c[0] == SLPOUT:
            tail = [c]
            continue
        if dcs:
            have.add(c[0])
        (tail if tail else body).append(c)
        last_page = c[1][0] if c[0] == PAGE_SELECT and c[1] else last_page
    extra = []
    if last_page != 0 and (COLMOD not in have or MADCTL not in have or not tail):
        extra.append((PAGE_SELECT, b"\x00", 0))
    if COLMOD not in have:
        extra.append((COLMOD, bytes([colmod]), 0))
    if MADCTL not in have:
        extra.append((MADCTL, bytes([madctl]), 0))
    if not tail:
        tail = [(SLPOUT, b"", 120)]
    elif tail[0][2] < 120:
        tail[0] = (SLPOUT, tail[0][1], 120)
    return body + extra + tail


def to_bytes(cmds):
    out = bytearray()
    for cmd, params, delay in cmds:
        if len(params) > 0x7F:
            raise ValueError("command 0x%02X has too many parameters" % cmd)
        # mipidsi reads 255 as 500 ms, so longer waits are split.
        delays = []
        while delay > 0:
            step = min(delay, 254)
            delays.append(step)
            delay -= step
        out += bytes([cmd, len(params) | (0x80 if delays else 0)]) + params
        if delays:
            out.append(delays[0])
            for extra in delays[1:]:
                out += bytes([0x00, 0x80, extra])  # NOP with a delay
    return bytes(out)


def decode(seq):
    """Inverse of to_bytes, following mipidsi's parser (for tests)."""
    i, out = 0, []
    while i < len(seq):
        cmd, n = seq[i], seq[i + 1]
        delay = bool(n & 0x80)
        n &= 0x7F
        params = seq[i + 2:i + 2 + n]
        ms = 0
        if delay:
            ms = seq[i + 2 + n]
            ms = 500 if ms == 255 else ms
        out.append((cmd, bytes(params), ms))
        i += 2 + n + (1 if delay else 0)
    return out


def main(argv):
    path = argv[1]
    name = argv[argv.index("--name") + 1] if "--name" in argv else "INIT_SEQUENCE"
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    cmds = finish(parse(text, yaml=path.endswith((".yaml", ".yml"))))
    data = to_bytes(cmds)
    print("# %d commands, %d bytes, from %s" % (len(cmds), len(data), path.replace("\\", "/").split("/")[-1]))
    print("%s = (" % name)
    for i in range(0, len(data), 16):
        print('    b"%s"' % "".join("\\x%02x" % b for b in data[i:i + 16]))
    print(")")


if __name__ == "__main__":
    main(sys.argv)
