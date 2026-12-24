"""Settings from /sd/frame.toml: a small TOML subset, defaults and validation.

Pure Python: runs under CPython (tests) and CircuitPython. Every problem is
reported and replaced by the key's default; nothing here raises to the caller,
because a bad config must never stop the slideshow.

Problem messages never include values, so passwords cannot leak into the log.
"""

MAX_CONFIG_BYTES = 16384


def _clock(v):
    # Stored as minutes after midnight so the scheduler needs no parsing.
    if not isinstance(v, str) or len(v) != 5 or v[2] != ":":
        raise ValueError('expected "HH:MM"')
    hh, mm = v[:2], v[3:]
    if not (hh.isdigit() and mm.isdigit()):
        raise ValueError('expected "HH:MM"')
    h, m = int(hh), int(mm)
    if h > 23 or m > 59:
        raise ValueError("time out of range")
    return h * 60 + m


def _string(maxlen):
    def check(v):
        if not isinstance(v, str):
            raise ValueError("expected a quoted string")
        if len(v) > maxlen:
            raise ValueError("longer than %d characters" % maxlen)
        return v
    return check


def _strings(maxlen, maxcount):
    """One string or a list of them; always gives a list."""
    one = _string(maxlen)

    def check(v):
        if not isinstance(v, list):
            v = [v]
        if len(v) > maxcount:
            raise ValueError("more than %d entries" % maxcount)
        return [one(s) for s in v]
    return check


def _int_range(lo, hi):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("expected a whole number")
        if v < lo or v > hi:
            raise ValueError("must be between %d and %d" % (lo, hi))
        return v
    return check


def _num_range(lo, hi):
    def check(v):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError("expected a number")
        if not (lo <= v <= hi):  # also rejects nan
            raise ValueError("must be between %s and %s" % (lo, hi))
        return float(v)
    return check


def _boolean(v):
    if not isinstance(v, bool):
        raise ValueError("expected true or false")
    return v


def _choice(*options):
    def check(v):
        if v not in options:
            raise ValueError("must be one of: " + ", ".join(options))
        return v
    return check


# key -> (default, validator). Defaults go through the validator too (see
# defaults()), so display_on/off defaults are written as text.
SCHEMA = {
    "wifi_ssid": ("", _string(32)),
    "wifi_password": ("", _string(64)),
    "seconds_per_photo": (60, _int_range(10, 86400)),
    "brightness": (0.8, _num_range(0.0, 1.0)),
    "ntp_server": ("pool.ntp.org", _strings(253, 5)),
    "utc_offset_hours": (-5, _num_range(-12.0, 14.0)),
    "dst": ("us", _choice("us", "none")),
    "orientation": ("landscape", _choice("landscape", "portrait")),
    "portrait_mode": ("fit", _choice("fit", "fill")),
    "order": ("random", _choice("random", "name", "date")),
    "shuffle": (True, _boolean),  # older name for order = "random" or "name"
    "display_on": ("07:00", _clock),
    "display_off": ("22:00", _clock),
    "web_password": ("", _string(128)),
    "panel": ("auto", _choice("auto", "v1", "v2")),
}


class Config:
    """Validated settings as attributes. display_on/off are minutes after midnight."""

    def __init__(self, values):
        for k in values:
            setattr(self, k, values[k])


def defaults():
    out = {}
    for key in SCHEMA:
        default, check = SCHEMA[key]
        out[key] = check(default)
    return out


def _is_bare_key(key):
    if not key:
        return False
    for c in key:
        if not (("a" <= c <= "z") or ("A" <= c <= "Z") or ("0" <= c <= "9") or c in "_-"):
            return False
    return True


_ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "t": "\t", "r": "\r"}


def _rest_is_comment(rest):
    rest = rest.strip()
    if rest and rest[0] != "#":
        raise ValueError("unexpected text after value")


def _parse_string(s):
    """Parse the quoted string that s starts with. Returns (string, rest)."""
    if s[0] == '"':
        out = []
        i = 1
        while i < len(s):
            c = s[i]
            if c == '"':
                return "".join(out), s[i + 1:]
            if c == "\\":
                i += 1
                if i >= len(s) or s[i] not in _ESCAPES:
                    raise ValueError("unsupported escape in string")
                out.append(_ESCAPES[s[i]])
            else:
                out.append(c)
            i += 1
        raise ValueError("unterminated string")
    end = s.find("'", 1)
    if end < 0:
        raise ValueError("unterminated string")
    return s[1:end], s[end + 1:]


def _parse_list(s):
    """Parse the list of strings that s starts with. Returns (list, rest)."""
    out = []
    s = s[1:].strip()
    while True:
        if not s or s[0] == "#":
            raise ValueError("a list must end with ] on the same line")
        if s[0] == "]":
            return out, s[1:]
        if s[0] not in "\"'":
            raise ValueError("expected quoted strings in the list")
        item, s = _parse_string(s)
        out.append(item)
        s = s.strip()
        if s and s[0] == ",":
            s = s[1:].strip()
        elif s and s[0] not in "]#":
            raise ValueError("expected a comma between list entries")


def _parse_value(s):
    if not s:
        raise ValueError("missing value")
    if s[0] in "\"'[":
        value, rest = _parse_list(s) if s[0] == "[" else _parse_string(s)
        _rest_is_comment(rest)
        return value

    hash_at = s.find("#")
    token = (s if hash_at < 0 else s[:hash_at]).strip()
    if token == "true":
        return True
    if token == "false":
        return False
    return _parse_number(token)


def _parse_number(token):
    # Whitelisting characters keeps out inf/nan/hex, which TOML allows but
    # which have no use here; it also avoids relying on int() accepting "_",
    # which CircuitPython does not.
    if not token:
        raise ValueError("missing value")
    is_float = False
    digits = []
    for i in range(len(token)):
        c = token[i]
        if "0" <= c <= "9":
            digits.append(c)
        elif c == "_":
            if i == 0 or i == len(token) - 1:
                raise ValueError("not a valid value")
        elif c in ".eE":
            is_float = True
            digits.append(c)
        elif c in "+-":
            digits.append(c)
        else:
            raise ValueError("not a valid value (strings need quotes)")
    text = "".join(digits)
    try:
        return float(text) if is_float else int(text)
    except ValueError:
        raise ValueError("not a valid number")


def parse(text):
    """Parse config text. Returns (values, problems).

    values holds a valid entry for every key in SCHEMA; problems is a list of
    human-readable strings, one per line or key that fell back to its default.
    """
    values = defaults()
    problems = []
    seen = {}
    if text and text[0] == "﻿":  # Windows Notepad writes a BOM
        text = text[1:]
    lineno = 0
    for line in text.split("\n"):
        lineno += 1
        line = line.strip()
        if not line or line[0] == "#":
            continue
        eq = line.find("=")
        if eq < 0:
            problems.append("line %d: expected key = value" % lineno)
            continue
        key = line[:eq].strip()
        if not _is_bare_key(key):
            problems.append("line %d: invalid key" % lineno)
            continue
        if key not in SCHEMA:
            problems.append("line %d: unknown key %s (ignored)" % (lineno, key))
            continue
        if key in seen:
            problems.append("line %d: %s already set on line %d; using this one"
                            % (lineno, key, seen[key]))
        seen[key] = lineno
        try:
            values[key] = SCHEMA[key][1](_parse_value(line[eq + 1:].strip()))
        except ValueError as e:
            values[key] = defaults()[key]
            problems.append("line %d: %s: %s; using default" % (lineno, key, e))
    if "shuffle" in seen and "order" not in seen:
        values["order"] = "random" if values["shuffle"] else "name"
    return values, problems


def load(path="/sd/frame.toml"):
    """Read and parse the config file. Returns (Config, problems); never raises."""
    try:
        with open(path, "r") as f:
            text = f.read(MAX_CONFIG_BYTES + 1)
    except OSError:
        return Config(defaults()), ["%s not found; using defaults" % path]
    except Exception as e:  # e.g. UnicodeError from a binary file
        return Config(defaults()), ["%s unreadable (%s); using defaults"
                                    % (path, type(e).__name__)]
    problems = []
    if len(text) > MAX_CONFIG_BYTES:
        text = text[:MAX_CONFIG_BYTES]
        problems.append("%s larger than %d bytes; rest ignored" % (path, MAX_CONFIG_BYTES))
    try:
        values, more = parse(text)
    except Exception as e:  # parser bug: still never stop the slideshow
        return Config(defaults()), problems + ["config parse failed (%s); using defaults"
                                               % type(e).__name__]
    return Config(values), problems + more
