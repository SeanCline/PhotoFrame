"""The whole frame (frame.app) on simulated hardware: real decoder, real
rotozoom port, real web server on localhost, virtual time."""

import base64
import http.client
import os
import threading

import numpy as np
import pytest
from PIL import Image

from frame import jpeginfo, photodate, schedule, sntp
from frame.app import App
from frame.store import StoreError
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

    def detach(self):
        self.path = None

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
    assert log.has("ntp: pool.ntp.org failed")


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


def fail_reads(monkeypatch, hw):
    """While the card is hung, reading photos fails the way it does on the board."""
    listdir, inspect = os.listdir, jpeginfo.inspect

    def guard(real):
        def f(path):
            if hw.sd_hung:
                raise OSError(5, "Input/output error")
            return real(path)
        return f

    monkeypatch.setattr(os, "listdir", guard(listdir))
    monkeypatch.setattr(jpeginfo, "inspect", guard(inspect))


def test_card_that_stops_answering_is_remounted(tmp_path, monkeypatch):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg(800, 600), "b.jpg": pillow_jpeg(600, 800)})
    fail_reads(monkeypatch, hw)
    run(app, hw, 5)
    hw.sd_hung = True
    run(app, hw, 100)
    assert hw.remounts == 1 and log.has("card: stopped answering; mounted again")
    assert log.path == hw.sd_root + "/frame.log"
    assert not log.has("skip") and not log.has("No photos")
    assert app.web is not None
    assert {k for k, _ in hw.display.frames} == {"photo"} and len(hw.display.frames) >= 3


def test_dead_card_says_so_and_recovers(tmp_path, monkeypatch):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg(800, 600)})
    fail_reads(monkeypatch, hw)
    run(app, hw, 5)
    hw.sd_hung, hw.remount_fixes = True, False
    run(app, hw, 100)
    assert hw.display.frames[-1][0] == "message" and len(hw.display.frames) == 2
    assert app.message.startswith("Can't read the photo card")
    assert app.web is None and log.path is None and hw.remounts > 5
    assert not log.has("skip") and not log.has("No photos")
    hw.remount_fixes = True
    run(app, hw, 15)
    assert hw.display.frames[-1][0] == "photo" and app.web is not None


def test_photo_is_not_skipped_for_a_card_failure(tmp_path, monkeypatch):
    # The card fails between two checks, just as a photo is being read.
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg(800, 600)})
    fail_reads(monkeypatch, hw)
    hw.sd_hung = True
    app.step()
    assert app.skipped == set() and app.card_lost_at is None
    app.step()
    assert hw.remounts == 1 and app.card_lost_at is None
    run(app, hw, 3)
    assert hw.display.frames[-1][0] == "photo"


DATE_TOML = TOML.replace("shuffle = false", 'order = "date"')


def dated_jpeg(date):
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x9003] = date
    return pillow_jpeg(800, 600, exif=exif.tobytes())


def shown(log):
    return [line.split()[1] for line in log.lines if line.startswith("ready ")]


def test_date_order(tmp_path):
    photos = {"a.jpg": dated_jpeg("2025:06:01 10:00:00"), "b.jpg": dated_jpeg("2023:06:01 10:00:00"),
              "PXL_20240601_100000000.jpg": pillow_jpeg(800, 600)}
    hw, app, log = boot(tmp_path, photos, DATE_TOML)
    assert log.has("dates: 3 photos in") and log.has("(2 dated by the photo, 1 by name, 0 by the file's date)")
    run(app, hw, 65)
    assert shown(log)[:3] == ["b.jpg", "PXL_20240601_100000000.jpg", "a.jpg"]
    # A deleted photo's date must not be used for a new one of the same name.
    app.store.delete("a.jpg")
    with open(app.store.photo_path("a.jpg"), "wb") as f:
        f.write(dated_jpeg("2020:06:01 10:00:00"))
    run(app, hw, 2)
    assert app.store.dates["a.jpg"].startswith("2020") and log.has("dates: 1 photos in")


def test_dates_are_not_read_for_other_orders(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg()})
    assert app.store.dates == {} and not log.has("dates:")


def test_unreadable_photo_does_not_stop_date_order(tmp_path, monkeypatch):
    real = photodate.read

    def read(path, name):
        if name == "bad.jpg":
            raise OSError(5, "Input/output error")
        return real(path, name)

    monkeypatch.setattr(photodate, "read", read)
    photos = {"a.jpg": dated_jpeg("2025:06:01 10:00:00"), "bad.jpg": b"", "b.jpg": dated_jpeg("2023:06:01 10:00:00")}
    hw, app, log = boot(tmp_path, photos, DATE_TOML)
    run(app, hw, 35)
    assert log.has("dates: cannot read bad.jpg") and shown(log)[:2] == ["b.jpg", "a.jpg"]


def test_card_failure_while_reading_dates_recovers(tmp_path, monkeypatch):
    photos = {"a.jpg": dated_jpeg("2025:06:01 10:00:00"), "b.jpg": dated_jpeg("2023:06:01 10:00:00")}
    real, state = photodate.read, {}

    def read(path, name):
        if "hw" in state and state["hw"].sd_hung:
            raise OSError(5, "Input/output error")
        return real(path, name)

    monkeypatch.setattr(photodate, "read", read)
    hw, app, log = boot(tmp_path, photos, DATE_TOML)
    state["hw"] = hw
    app.store.dates.clear()
    app.library_changed = True
    hw.sd_hung = True
    app.step()
    assert app.library_changed and app.store.dates == {}
    run(app, hw, 15)
    assert hw.remounts == 1 and len(app.store.dates) == 2 and shown(log)[0] == "b.jpg"


def test_card_is_lent_to_a_computer_and_taken_back(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg(800, 600)})
    run(app, hw, 5)
    assert app.lent is None and not hw.usb_writable
    hw.usb = True
    run(app, hw, 20)
    # Not picked up yet: this must not be mistaken for an eject.
    assert app.lent == "offered" and hw.usb_writable and log.path is None
    hw.usb_locked = True
    run(app, hw, 60)
    assert app.lent == "taken" and hw.usb_writable
    for write in (lambda: app.store.delete("a.jpg"), lambda: app.store.begin_upload("b.jpg", 9),
                  lambda: app.store.begin_thumb("a.jpg", 9)):
        with pytest.raises(StoreError) as e:
            write()
        assert e.value.status == 503
    shown_before = len(shown(log))
    with open(os.path.join(hw.sd_root, "photos", "new.jpg"), "wb") as f:
        f.write(pillow_jpeg(600, 800))
    run(app, hw, 60)
    assert len(shown(log)) > shown_before and "new.jpg" not in shown(log)
    hw.usb_locked = False  # ejected, cable still in
    run(app, hw, 70)
    assert app.lent is None and not hw.usb_writable and not app.store.lent
    assert log.path == hw.sd_root + "/frame.log" and "new.jpg" in shown(log)
    hw.usb = False
    run(app, hw, 6)
    hw.usb = True
    run(app, hw, 6)
    assert app.lent == "offered"


def test_unplugged_before_the_computer_picked_up_the_card(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg(800, 600)})
    hw.usb = True
    run(app, hw, 6)
    hw.usb = False
    run(app, hw, 6)
    assert app.lent is None and not hw.usb_writable and not app.store.lent


def test_card_the_computer_left_unmountable(tmp_path):
    hw, app, log = boot(tmp_path, {"a.jpg": pillow_jpeg(800, 600)})
    hw.usb = hw.usb_locked = True
    run(app, hw, 12)
    hw.usb_locked, hw.usb_mount_error = False, OSError(19, "No such device")
    hw.sd_hung, hw.remount_fixes = True, False
    run(app, hw, 30)
    assert app.message.startswith("Can't read the photo card") and app.web is None
    hw.usb_mount_error, hw.remount_fixes = None, True
    run(app, hw, 15)
    assert hw.display.frames[-1][0] == "photo" and app.web is not None
    assert log.has("cannot mount after USB")


def test_no_photos_message_while_lent(tmp_path):
    hw, app, log = boot(tmp_path, {})
    hw.usb = hw.usb_locked = True
    run(app, hw, 12)
    assert "eject the drive" in app.message
    with open(os.path.join(hw.sd_root, "photos", "a.jpg"), "wb") as f:
        f.write(pillow_jpeg(800, 600))
    hw.usb_locked = False
    run(app, hw, 12)
    assert hw.display.frames[-1][0] == "photo"


def test_ntp_servers_are_tried_in_order(tmp_path, monkeypatch):
    asked = []

    def query(pool, server, timeout_s=5.0):
        asked.append(server)
        if server == "down.example":
            raise OSError("timed out")
        return NOON_EDT + 100

    monkeypatch.setattr(sntp, "query", query)
    toml = TOML + 'ntp_server = ["down.example", "up.example", "unused.example"]\n'
    hw, app, log = boot(tmp_path, {}, toml)
    assert asked == ["down.example", "up.example"] and hw.utc() == NOON_EDT + 100
    assert log.has("ntp: down.example failed (timed out)") and log.has("UTC, from up.example")
