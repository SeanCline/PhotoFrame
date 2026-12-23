"""End-to-end tests of the web UI over real sockets on localhost."""

import base64
import http.client
import io
import json
import os
import socket
import threading
import time

import pytest
from PIL import Image

from frame import jpeginfo
from frame.httpd import HttpServer
from frame.store import PhotoStore
from frame.web import WebUI
from jpegs import pillow_jpeg

PASSWORD = "correct horse"


class Frame:
    def __init__(self, root, password=PASSWORD, statvfs=None):
        self.changes = 0
        self.logs = []
        self.store = PhotoStore(str(root), jpeginfo.inspect, on_change=self._changed,
                                statvfs=statvfs)
        self.store.prepare()
        self.ui = WebUI(self.store, password, log=self.logs.append)
        self.server = HttpServer(socket, self.ui, port=0, host="127.0.0.1", timeout_s=2,
                                 log=self.logs.append)
        self.server.start()
        self.port = self.server.sock.getsockname()[1]
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _changed(self):
        self.changes += 1

    def _run(self):
        while not self._stop.is_set():
            if not self.server.poll(0.05):
                time.sleep(0.002)

    def close(self):
        self._stop.set()
        self.thread.join()
        self.server.stop()

    def request(self, method, path, body=None, auth=PASSWORD, csrf=True, headers=None):
        h = dict(headers or {})
        if auth is not None:
            h["Authorization"] = "Basic " + base64.b64encode(("u:" + auth).encode()).decode()
        if csrf:
            h["X-Frame-Request"] = "1"
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r

    def photos(self):
        return sorted(os.listdir(self.store.photo_dir))

    def tmp(self):
        return os.listdir(self.store.tmp_dir)


@pytest.fixture
def frame(tmp_path):
    f = Frame(tmp_path)
    yield f
    f.close()


def test_auth_required_everywhere(frame):
    for method, path in [("GET", "/"), ("GET", "/api/photos"), ("PUT", "/api/photos/a.jpg"),
                         ("POST", "/api/photos/a.jpg/delete"), ("GET", "/nope")]:
        status, _, r = frame.request(method, path, auth=None)
        assert status == 401 and "Basic" in r.getheader("WWW-Authenticate")
    assert frame.request("GET", "/", auth="wrong")[0] == 401


def test_lockout_after_repeated_wrong_passwords(frame):
    for _ in range(5):
        assert frame.request("GET", "/", auth="nope")[0] == 401
    assert frame.request("GET", "/")[0] == 429  # even the right password, for a while


def test_page_and_empty_list(frame):
    status, body, r = frame.request("GET", "/")
    assert status == 200 and b"<title>Photo Frame</title>" in body
    assert r.getheader("Content-Type").startswith("text/html")
    status, body, _ = frame.request("GET", "/api/photos")
    assert status == 200 and b'"photos": []' in body


def test_unreadable_card_is_an_error_not_an_empty_list(frame, monkeypatch):
    def dead(path):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "listdir", dead)
    status, body, _ = frame.request("GET", "/api/photos")
    assert status == 500 and b"photo card" in body


def test_upload_valid_photo(frame):
    data = pillow_jpeg(640, 480, orientation=6)
    status, body, _ = frame.request("PUT", "/api/photos/PXL_1.jpg", body=data)
    assert status == 201, body
    assert frame.photos() == ["PXL_1.jpg"] and frame.tmp() == []
    assert frame.changes == 1
    with open(os.path.join(frame.store.photo_dir, "PXL_1.jpg"), "rb") as f:
        assert f.read() == data
    _, body, _ = frame.request("GET", "/api/photos")
    assert b"PXL_1.jpg" in body and str(len(data)).encode() in body


@pytest.mark.parametrize("name,data,status", [
    ("bad%20name.jpg", pillow_jpeg(), 400),
    ("..%2Fescape.jpg", pillow_jpeg(), 400),
    ("photo.png", pillow_jpeg(), 400),
    ("prog.jpg", pillow_jpeg(progressive=True), 415),
    ("text.jpg", b"definitely not a jpeg", 415),
    ("cut.jpg", pillow_jpeg(800, 600, quality=95)[:5000], 415),
])
def test_rejected_uploads_leave_nothing(frame, name, data, status):
    got, body, _ = frame.request("PUT", "/api/photos/" + name, body=data)
    assert got == status, body
    assert frame.photos() == [] and frame.tmp() == [] and frame.changes == 0


def test_duplicate_name_rejected(frame):
    assert frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg())[0] == 201
    assert frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg(32, 32))[0] == 409
    assert frame.tmp() == []


def test_state_changes_need_csrf_header(frame):
    assert frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg(), csrf=False)[0] == 403
    assert frame.photos() == []


def test_upload_needs_length(frame):
    c = socket.create_connection(("127.0.0.1", frame.port))
    auth = base64.b64encode(("u:" + PASSWORD).encode())
    c.sendall(b"PUT /api/photos/a.jpg HTTP/1.1\r\nAuthorization: Basic " + auth
              + b"\r\nX-Frame-Request: 1\r\n\r\n")
    assert c.recv(100).startswith(b"HTTP/1.1 411")
    c.close()


def test_large_photo_streams(frame):
    # About 9 MB: as large as Pixel photos get.
    img = Image.effect_noise((2600, 1950), 80).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=97)
    data = buf.getvalue()
    assert len(data) > 4_000_000
    t = time.perf_counter()
    status, body, _ = frame.request("PUT", "/api/photos/big.jpg", body=data)
    assert status == 201, body
    assert os.path.getsize(os.path.join(frame.store.photo_dir, "big.jpg")) == len(data)
    assert time.perf_counter() - t < 20


def test_client_vanishing_mid_upload_leaves_nothing(frame):
    data = pillow_jpeg(800, 600, quality=95)
    c = socket.create_connection(("127.0.0.1", frame.port))
    auth = base64.b64encode(("u:" + PASSWORD).encode())
    c.sendall(b"PUT /api/photos/a.jpg HTTP/1.1\r\nAuthorization: Basic " + auth
              + b"\r\nX-Frame-Request: 1\r\nContent-Length: %d\r\n\r\n" % len(data))
    c.sendall(data[:len(data) // 2])
    time.sleep(0.2)
    c.close()
    deadline = time.time() + 5
    while frame.server.busy and time.time() < deadline:
        time.sleep(0.05)
    assert frame.photos() == [] and frame.tmp() == []
    # and the server still works
    assert frame.request("GET", "/api/photos")[0] == 200


def test_stalled_client_times_out(frame):
    c = socket.create_connection(("127.0.0.1", frame.port))
    c.sendall(b"GET / HTTP/1.1\r\n")  # never finishes the headers
    c.settimeout(5)
    assert c.recv(100).startswith(b"HTTP/1.1 408")
    c.close()


def test_unauthenticated_upload_is_refused_before_body(frame):
    c = socket.create_connection(("127.0.0.1", frame.port))
    c.sendall(b"PUT /api/photos/a.jpg HTTP/1.1\r\nX-Frame-Request: 1\r\n"
              b"Content-Length: 50000000\r\n\r\n")
    c.settimeout(5)
    assert c.recv(100).startswith(b"HTTP/1.1 401")
    c.close()


def test_delete(frame):
    frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg())
    assert frame.request("POST", "/api/photos/a.jpg/delete", csrf=False)[0] == 403
    assert frame.request("PUT", "/api/photos/a.jpg/delete", body=b"x")[0] in (400, 405)
    assert frame.request("POST", "/api/photos/zzz.jpg/delete")[0] == 404
    assert frame.request("POST", "/api/photos/a.jpg/delete")[0] == 204
    assert frame.photos() == [] and frame.changes == 2


def test_delete_pc_copied_name_with_space(frame):
    open(os.path.join(frame.store.photo_dir, "IMG 01.jpg"), "wb").write(pillow_jpeg())
    assert frame.request("POST", "/api/photos/IMG%2001.jpg/delete")[0] == 204
    assert frame.photos() == []


@pytest.mark.parametrize("path", [
    "/api/photos/..%2F..%2Fframe.toml/delete",
    "/api/photos/../frame.toml/delete",
    "/api/photos/%2E%2E/delete",
    "/api/photos/.tmp/delete",
])
def test_delete_cannot_escape(frame, path, tmp_path):
    (tmp_path / "frame.toml").write_text("x")
    assert frame.request("POST", path)[0] in (400, 404)
    assert (tmp_path / "frame.toml").exists()


def test_not_found_and_bad_requests(frame):
    assert frame.request("GET", "/frame.toml")[0] == 404
    assert frame.request("GET", "/api/photos/a.jpg")[0] == 404
    c = socket.create_connection(("127.0.0.1", frame.port))
    c.sendall(b"garbage\r\n\r\n")
    assert c.recv(100).startswith(b"HTTP/1.1 400")
    c.close()
    c = socket.create_connection(("127.0.0.1", frame.port))
    c.sendall(b"GET / HTTP/1.1\r\nX: " + b"a" * 10000 + b"\r\n\r\n")
    assert c.recv(100).startswith(b"HTTP/1.1 431")
    c.close()


def test_full_card_rejected_before_upload(tmp_path):
    f = Frame(tmp_path, statvfs=lambda p: (4096, 0, 0, 0, 100))  # 400 KB free
    try:
        status, _, _ = f.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg(800, 600))
        assert status == 507 and f.photos() == []
    finally:
        f.close()


def test_store_prepare_clears_interrupted_upload(tmp_path):
    (tmp_path / ".tmp").mkdir()
    (tmp_path / ".tmp" / "upload.part").write_bytes(b"half a photo")
    s = PhotoStore(str(tmp_path), jpeginfo.inspect)
    s.prepare()
    assert os.listdir(s.tmp_dir) == [] and os.path.isdir(s.photo_dir)


def test_empty_password_refused():
    with pytest.raises(ValueError):
        WebUI(None, "")


def noise_jpeg(w, h):
    buf = io.BytesIO()
    Image.effect_noise((w, h), 80).convert("RGB").save(buf, "JPEG", quality=95)
    return buf.getvalue()


def test_photo_download_streams_whole_file(frame):
    data = noise_jpeg(1600, 1200)  # about 1.5 MB: many CHUNKs
    assert frame.request("PUT", "/api/photos/big.jpg", body=data)[0] == 201
    status, body, r = frame.request("GET", "/api/photos/big.jpg?v=1")
    assert status == 200 and body == data and r.getheader("Content-Type") == "image/jpeg"
    assert "max-age" in r.getheader("Cache-Control")


def test_photo_download_needs_auth(frame):
    frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg())
    assert frame.request("GET", "/api/photos/a.jpg", auth=None)[0] == 401


@pytest.mark.parametrize("path", ["/api/photos/..%2Fframe.toml", "/api/photos/../frame.toml",
                                  "/api/thumbs/..%2Fframe.toml", "/api/photos/.tmp",
                                  "/api/thumbs/..%2Fphotos%2Fa.jpg"])
def test_downloads_cannot_escape(frame, path, tmp_path):
    (tmp_path / "frame.toml").write_text("secret")
    frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg())
    status, body, _ = frame.request("GET", path)
    assert status in (400, 404) and b"secret" not in body


def test_thumbnails(frame):
    frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg())
    listing = json.loads(frame.request("GET", "/api/photos")[1])
    assert listing["photos"][0]["thumb"] is False
    assert frame.request("GET", "/api/thumbs/a.jpg")[0] == 404
    thumb = pillow_jpeg(80, 60)
    assert frame.request("PUT", "/api/thumbs/a.jpg", body=thumb, csrf=False)[0] == 403
    assert frame.request("PUT", "/api/thumbs/a.jpg", body=thumb)[0] == 201
    assert frame.request("PUT", "/api/thumbs/a.jpg", body=thumb)[0] == 201  # replaces
    assert frame.request("GET", "/api/thumbs/a.jpg")[1] == thumb
    assert json.loads(frame.request("GET", "/api/photos")[1])["photos"][0]["thumb"] is True
    assert frame.changes == 1  # thumbnails don't disturb the slideshow
    assert frame.request("PUT", "/api/thumbs/none.jpg", body=thumb)[0] == 404
    assert frame.request("PUT", "/api/thumbs/a.jpg", body=b"not a jpeg")[0] == 415
    assert frame.request("GET", "/api/thumbs/a.jpg")[1] == thumb  # bad upload left it alone
    assert frame.request("PUT", "/api/thumbs/a.jpg", body=b"\xff\xd8" + bytes(300000))[0] == 413
    assert frame.request("POST", "/api/photos/a.jpg/delete")[0] == 204
    assert os.listdir(frame.store.thumb_dir) == [] and os.listdir(frame.store.tmp_dir) == []


def test_prepare_drops_orphan_thumbnails(frame):
    frame.request("PUT", "/api/photos/a.jpg", body=pillow_jpeg())
    frame.request("PUT", "/api/thumbs/a.jpg", body=pillow_jpeg(80, 60))
    os.remove(frame.store.photo_path("a.jpg"))  # deleted on a PC
    frame.store.prepare()
    assert os.listdir(frame.store.thumb_dir) == []


def test_page_has_gallery(frame):
    page = frame.request("GET", "/")[1].decode()
    assert 'id="grid"' in page and "Delete selected" in page and "/api/thumbs/" in page
