"""The photo folder on the SD card: list, add atomically, delete.

The only code that writes photos. It knows nothing about HTTP, so the web UI
today and a remote sync later share the same rules. Pure Python on top of os.

Layout under root (normally /sd):
  photos/   the slideshow reads only this
  .tmp/     uploads in progress; emptied at startup
"""

import os

from frame import library

MAX_PHOTO_BYTES = 40 * 1024 * 1024


class StoreError(Exception):
    """A rejected operation. status is the HTTP-style code callers may use."""

    def __init__(self, message, status=400):
        Exception.__init__(self, message)
        self.status = status


def _join(*parts):
    return "/".join(parts)


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


class Upload:
    """One photo being written. Call write() per chunk, then commit() or abort()."""

    def __init__(self, store, name, size):
        self.store = store
        self.name = name
        self.size = size
        self.received = 0
        self.tmp = _join(store.tmp_dir, "upload.part")
        _remove_quietly(self.tmp)
        self.f = open(self.tmp, "wb")

    def write(self, chunk):
        if self.received + len(chunk) > self.size:
            raise StoreError("more data than announced")
        self.f.write(chunk)
        self.received += len(chunk)

    def commit(self):
        """Validate and move into place. Returns the validator's result."""
        try:
            self.f.close()
            if self.received != self.size:
                raise StoreError("upload incomplete")
            try:
                info = self.store.validate(self.tmp)
            except Exception as e:  # the validator's own error type, e.g. JpegError
                raise StoreError("not a supported JPEG: %s" % e, 415)
            final = _join(self.store.photo_dir, self.name)
            if _exists(final):
                raise StoreError("a photo with that name already exists", 409)
            os.rename(self.tmp, final)
        except BaseException:
            _remove_quietly(self.tmp)
            raise
        self.store.changed()
        return info

    def abort(self):
        try:
            self.f.close()
        except Exception:
            pass
        _remove_quietly(self.tmp)


class PhotoStore:
    def __init__(self, root, validate, on_change=None, statvfs=None):
        self.root = root
        self.photo_dir = _join(root, "photos")
        self.tmp_dir = _join(root, ".tmp")
        self.validate = validate  # path -> info, raises on a bad file
        self.on_change = on_change
        self._statvfs = statvfs if statvfs is not None else getattr(os, "statvfs", None)
        self.uploading = False

    def prepare(self):
        """Create folders and clear leftovers from an interrupted upload."""
        for d in (self.photo_dir, self.tmp_dir):
            if not _exists(d):
                os.mkdir(d)
        for name in os.listdir(self.tmp_dir):
            _remove_quietly(_join(self.tmp_dir, name))

    def names(self):
        try:
            return library.list_photos(os.listdir(self.photo_dir))
        except OSError:
            return []

    def photo_path(self, name):
        return _join(self.photo_dir, name)

    def entries(self):
        out = []
        for name in self.names():
            try:
                size = os.stat(self.photo_path(name))[6]
            except OSError:
                continue
            out.append((name, size))
        return out

    def free_bytes(self):
        if self._statvfs is None:
            return None
        try:
            st = self._statvfs(self.root)
            return st[0] * st[4]  # f_bsize * f_bavail
        except OSError:
            return None

    def begin_upload(self, name, size):
        if not library.is_valid_upload_name(name):
            raise StoreError("invalid file name (use letters, digits, . _ - and .jpg)")
        if size <= 0 or size > MAX_PHOTO_BYTES:
            raise StoreError("file size out of range", 413)
        if _exists(self.photo_path(name)):
            raise StoreError("a photo with that name already exists", 409)
        free = self.free_bytes()
        if free is not None and size + 1024 * 1024 > free:
            raise StoreError("not enough space on the card", 507)
        return Upload(self, name, size)

    def delete(self, name):
        # Only names that are listed can be deleted, so no path tricks reach
        # os.remove even for names copied on from a PC.
        if not library.is_listable(name) or name not in self.names():
            raise StoreError("no such photo", 404)
        os.remove(self.photo_path(name))
        self.changed()

    def changed(self):
        if self.on_change is not None:
            self.on_change()
