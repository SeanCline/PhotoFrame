"""The whole frame (frame.app) on simulated hardware: real decoder, real
rotozoom port, real web server on localhost, virtual time."""

import base64
import http.client
import os
import threading

import numpy as np
import pytest
from PIL import Image

from frame import schedule, sntp
from frame.app import App
from jpegs import pillow_jpeg
from tools.sim import hardware as sim
from tools.tjpgd_host import tjpgd

pytestmark = pytest.mark.skipif(not tjpgd.available(), reason="host TJpgDec not built")

NOON_EDT = schedule.epoch_from_tuple(2026, 7, 4, 16, 0, 0)
NIGHT_EDT = schedule.epoch_from_tuple(2026, 7, 5, 3, 0, 0)  # 23:00 EDT

TOML = """
wifi_ssid = "home"
wifi_password = "secret"
web_password = "pw"
seconds_per_photo = 30
shuffle = false
"""

QUAD = {"tl": (255, 0, 0), "tr": (0, 255, 0), "bl": (0, 0, 255), "br": (255, 255, 255)}


def quadrants(w, h):
    img = Image.new("RGB", (w, h))
    img.paste(QUAD["tl"], (0, 0, w // 2, h // 2))
    img.paste(QUAD["tr"], (w // 2, 0, w, h // 2))
    img.paste(QUAD["bl"], (0, h // 2, w // 2, h))
    img.paste(QUAD["br"], (w // 2, h // 2, w, h))
    return img


# How each EXIF orientation stores an upright image (inverse of exif_transpose).
STORE = {1: None, 3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_90,
         8: Image.Transpose.ROTATE_270}


def stored_jpeg(upright, orientation):
    t = STORE[orientation]
    img = upright if t is None else upright.transpose(t)
    exif = Image.Exif()
    exif[0x0112] = orientation
    path_bytes = __import__("io").BytesIO()
    img.save(path_bytes, "JPEG", quality=95, exif=exif.tobytes())
    return path_bytes.getvalue()


class Log:
    def __init__(self):
        self.lines = []

    def attach(self, path):
        self.path = path

    def __call__(self, msg):
        self.lines.append(msg)

    def has(self, text):
        return any(text in line for line in self.lines)


def make_sd(tmp_path, photos, toml=TOML):
    root = tmp_path / "sd"
    (root / "photos").mkdir(parents=True)
    if toml is not None:
        (root / "frame.toml").write_text(toml, encoding="utf-8")
    for name, data in photos.items():
        (root / "photos" / name).write_bytes(data)
    return str(root)


def boot(tmp_path, photos, toml=TOML, utc=NOON_EDT, **hw_kw):
    hw = sim.SimHardware(make_sd(tmp_path, photos, toml), utc, **hw_kw)
    log = Log()
    app = App(hw, log)
    app.start()
    return hw, app, log


def run(app, hw, seconds, step=1.0):
    end = hw.t + seconds
    while hw.t < end:
        app.step()
        hw.advance(step)


def color_at(img, x, y):
    return tuple(int(c) for c in np.asarray(img)[y, x])


def close(c1, c2, tol=40):
    return all(abs(a - b) <= tol for a, b in zip(c1, c2))


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_landscape_photo_shown_upright_full_screen(tmp_path, orientation):
    # Upright 1280x800 image: exactly fills the 1280x800 screen.
    hw, app, log = boot(tmp_path, {"a.jpg": stored_jpeg(quadrants(1280, 800), orientation)})
    app.step()
    kind, img = hw.display.frames[-1]
    assert kind == "photo" and img.size == (1280, 800)
    for key, (x, y) in {"tl": (320, 200), "tr": (960, 200), "bl": (320, 600),
                        "br": (960, 600)}.items():
        assert close(color_at(img, x, y), QUAD[key]), (orientation, key)
    # cover mode: corners are image, not black
    assert color_at(img, 1, 1) != (0, 0, 0) and color_at(img, 1278, 798) != (0, 0, 0)


@pytest.mark.parametrize("orientation", [1, 6])
def test_portrait_photo_letterboxed_upright(tmp_path, orientation):
    # Upright 500x800 shown in fit mode: centred, black bars left and right.
    hw, app, log = boot(tmp_path, {"p.jpg": stored_jpeg(quadrants(500, 800), orientation)})
    app.step()
    img = hw.display.screen()
    assert close(color_at(img, 100, 400), (0, 0, 0), 5)
    assert close(color_at(img, 1180, 400), (0, 0, 0), 5)
    left = 390
    for key, (x, y) in {"tl": (left + 125, 200), "tr": (left + 375, 200),
                        "bl": (left + 125, 600), "br": (left + 375, 600)}.items():
        assert close(color_at(img, x, y), QUAD[key]), (orientation, key)


def test_portrait_fill_mode_covers(tmp_path):
    toml = TOML + 'portrait_mode = "fill"\n'
    hw, app, log = boot(tmp_path, {"p.jpg": stored_jpeg(quadrants(500, 800), 6)}, toml)
    app.step()
    img = hw.display.screen()
    assert not close(color_at(img, 5, 400), (0, 0, 0), 5)


def test_slideshow_timing_and_skips(tmp_path):
    photos = {
        "a.jpg": pillow_jpeg(800, 600),
        "b.jpg": pillow_jpeg(800, 600, progressive=True),
        "c.jpg": b"not a jpeg",
        "d.jpg": pillow_jpeg(600, 800),
    }
    hw, app, log = boot(tmp_path, photos)
    run(app, hw, 5)
    assert [k for k, _ in hw.display.frames] == ["photo"]
    run(app, hw, 30)
    assert [k for k, _ in hw.display.frames] == ["photo", "photo"]
    assert log.has("skip b.jpg: progressive JPEG") and log.has("skip c.jpg: not a JPEG")
    run(app, hw, 120)
    assert sum(1 for line in log.lines if line.startswith("skip b.jpg")) == 1


def test_bad_files_do_not_stall_when_all_are_bad(tmp_path):
    hw, app, log = boot(tmp_path, {"x.jpg": b"junk", "y.jpg": b"junk"})
    run(app, hw, 5)
    assert hw.display.frames[-1][0] == "message"
    assert "No photos to show" in log.lines[-1] or log.has("No photos to show")


def test_no_photos_message_shows_web_address(tmp_path):
    hw, app, log = boot(tmp_path, {})
    app.step()
    assert log.has("No photos to show - Add some at http://127.0.0.1")


def test_display_off_at_night_and_back_on(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg()}, utc=NIGHT_EDT)
    run(app, hw, 60)
    assert hw.display.brightness == 0.0 and hw.display.frames == []
    run(app, hw, 8 * 3600 + 60, step=30)  # past 07:00 EDT
    assert hw.display.brightness == pytest.approx(0.8)
    assert hw.display.frames and hw.display.frames[-1][0] == "photo"


def test_broken_config_still_shows_photos(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg()}, toml="seconds_per_photo = banana\n\x00")
    app.step()
    assert hw.display.frames[-1][0] == "photo"
    assert log.has("config: line 1: seconds_per_photo")
    assert app.web is None  # no password configured: web UI stays off


def test_missing_config_uses_defaults(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg()}, toml=None)
    app.step()
    assert hw.display.frames[-1][0] == "photo" and log.has("not found; using defaults")


def test_offline_frame_still_runs(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg()}, wifi=False)
    app.step()
    assert hw.display.frames[-1][0] == "photo" and log.has("wifi: not connected")
    assert app.web is None


def test_waits_for_sd_card(tmp_path):
    class LateCard(sim.SimHardware):
        def sleep(self, s):
            super().sleep(s)
            self.sd_present = True

    hw = LateCard(make_sd(tmp_path, {"a.jpg": pillow_jpeg()}), NOON_EDT, sd_present=False)
    log = Log()
    App(hw, log).start()
    assert hw.messages == ["Insert the photo card"] and log.has("sd: not mounted")


def test_rtc_time_used_and_ntp_failure_logged(tmp_path):
    rtc = sim.SimRTC((2026, 12, 8, 12, 0, 0))
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg()}, rtc=rtc)
    assert hw.utc() == schedule.epoch_from_tuple(2026, 12, 8, 12, 0, 0)
    assert log.has("ntp: failed")


def test_ntp_time_written_to_rtc(tmp_path, monkeypatch):
    t = schedule.epoch_from_tuple(2026, 12, 8, 20, 30, 15)
    monkeypatch.setattr(sntp, "query", lambda pool, server, timeout_s=5.0: t)
    rtc = sim.SimRTC(None)
    hw, app, log = boot(tmp_path, {}, rtc=rtc)
    assert hw.utc() == t
    assert rtc.writes == [(2026, 12, 8, 20, 30, 15, schedule.weekday(t // 86400))]


def test_upload_while_running_joins_the_slideshow(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg(800, 600)})
    run(app, hw, 2)
    port = app.web.sock.getsockname()[1]
    result = {}

    def client():
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("PUT", "/api/photos/new.jpg", body=pillow_jpeg(640, 480),
                  headers={"Authorization": "Basic " + base64.b64encode(b"u:pw").decode(),
                           "X-Frame-Request": "1"})
        result["status"] = c.getresponse().status

    th = threading.Thread(target=client)
    th.start()
    while th.is_alive():
        app.step()
    th.join()
    assert result["status"] == 201
    app.step()
    assert log.has("library: 2 photos")
    run(app, hw, 35)
    assert log.has("ready new.jpg")
    assert os.listdir(os.path.join(hw.sd_root, ".tmp")) == []


def test_watchdog_started_and_fed(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg()})
    before = hw.fed
    run(app, hw, 10)
    assert hw.watchdog == 60 and hw.fed > before


def c6_image():
    head = bytearray(112)
    head[0], head[1], head[12] = 0xE9, 1, 13
    head[28:32] = (80).to_bytes(4, "little")
    head[32:36] = (0xABCD5432).to_bytes(4, "little")
    head[48:55] = b"2.12.13"
    head[80:95] = b"network_adapter"
    return bytes(head) + bytes(16)


@pytest.mark.parametrize("fails", [False, True])
def test_c6_update_at_startup(tmp_path, fails):
    root = make_sd(tmp_path, {"a.jpg": pillow_jpeg(800, 600)})
    with open(os.path.join(root, "esp32c6-hosted-ota.bin"), "wb") as f:
        f.write(c6_image())
    hw, log = sim.SimHardware(root, NIGHT_EDT), Log()
    hw.c6 = "esp32c6 ESP-Hosted 2.3.2"
    hw.c6_error = OSError("timed out") if fails else None
    app = App(hw, log)
    if fails:
        app.start()  # carries on as before
        assert log.has("c6: not updated") and log.has("wifi: connected")
        assert app.lit is False
    else:
        with pytest.raises(sim.SimReset):
            app.start()
        assert not log.has("wifi:")
