"""Photo list, play order and filename rules. Pure Python.

Knows nothing about how files arrive (web upload today, remote sync later):
callers hand it directory listings and it hands back names to show.
"""

import random

MAX_NAME_LEN = 100
_UPLOAD_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"


def has_photo_ext(name):
    # endswith() with a tuple is not available on CircuitPython.
    low = name.lower()
    return low.endswith(".jpg") or low.endswith(".jpeg")


def is_valid_upload_name(name):
    """Strict rule for names created through the web UI."""
    if not name or len(name) > MAX_NAME_LEN or name[0] == "." or ".." in name:
        return False
    for c in name:
        if c not in _UPLOAD_CHARS:
            return False
    return has_photo_ext(name)


def is_listable(name):
    """Looser rule for files already on the card, which may have been copied
    from a PC with spaces or other characters. Hidden files are skipped,
    which also drops macOS "._name.jpg" resource-fork files."""
    if not name or name[0] == ".":
        return False
    for c in "/\\\x00":
        if c in name:
            return False
    return has_photo_ext(name)


def list_photos(names):
    """Filter a directory listing down to photo names, sorted."""
    return sorted(n for n in names if is_listable(n))


def _shuffle(items, rng):
    # Fisher-Yates; CircuitPython's random has no shuffle().
    for i in range(len(items) - 1, 0, -1):
        j = rng.randrange(i + 1)
        items[i], items[j] = items[j], items[i]


class Playlist:
    """Endless play order over a changing set of names.

    Shuffle mode plays every photo once per pass in random order, and a new
    pass never starts with the photo that ended the last one. Otherwise the
    order is by key(name), then by name. update() lets uploads and deletes
    take effect without restarting the pass.
    """

    def __init__(self, names, shuffle=True, rng=None, key=None):
        self.shuffle = shuffle
        self.key = key
        self.rng = rng if rng is not None else random
        self.last = None
        # Kept because key() may no longer know a photo once it is deleted.
        self._last_key = None
        self._order = []
        self._i = 0
        self._names = set()
        self.update(names)

    def __len__(self):
        return len(self._names)

    def _sort_key(self, name):
        return (self.key(name) if self.key is not None else "", name)

    def _new_pass(self):
        order = sorted(self._names, key=self._sort_key)
        if self.shuffle:
            _shuffle(order, self.rng)
            if len(order) > 1 and order[0] == self.last:
                j = 1 + self.rng.randrange(len(order) - 1)
                order[0], order[j] = order[j], order[0]
        self._order = order
        self._i = 0

    def next(self):
        """Name of the next photo to show, or None if there are none."""
        if not self._names:
            return None
        if self._i >= len(self._order):
            self._new_pass()
        name = self._order[self._i]
        self._i += 1
        self.last = name
        self._last_key = self._sort_key(name)
        return name

    def update(self, names):
        """Replace the set of names, keeping the current pass's position."""
        new = set(names)
        played = [n for n in self._order[:self._i] if n in new]
        if not self.shuffle:
            # Resume after the last photo shown.
            self._names = new
            self._order = sorted(new, key=self._sort_key)
            i = 0
            if self._last_key is not None:
                while i < len(self._order) and self._sort_key(self._order[i]) <= self._last_key:
                    i += 1
            self._i = i
            return
        remaining = [n for n in self._order[self._i:] if n in new]
        known = set(played)
        for n in remaining:
            known.add(n)
        for n in sorted(new):
            if n not in known:
                remaining.insert(self.rng.randrange(len(remaining) + 1), n)
        self._names = new
        self._order = played + remaining
        self._i = len(played)
