"""The frame's main loop: startup sequence and slideshow.

Hardware is reached only through `hw` (frame/hardware.py on the device,
tools/sim/hardware.py on the desktop), so this whole loop runs in the
simulator and in tests. Nothing in here may stop the slideshow: every
failure is logged and the frame carries on with what still works.

startup: watchdog -> SD -> config -> display -> RTC -> Wi-Fi/NTP -> web UI
loop:    web poll -> card and USB -> schedule -> show prepared photo when due -> prepare next
"""

from frame import config, geometry, library, schedule
from frame.render import Renderer, RenderError
from frame.store import PhotoStore
from frame import jpeginfo

WATCHDOG_S = 60
SD_RETRY_S = 10
CARD_CHECK_S = 10
USB_CHECK_S = 5
WIFI_RETRY_S = 600
NTP_EVERY_S = 24 * 3600
SCHEDULE_CHECK_S = 20
IDLE_SLEEP_S = 0.02
WEB_BUDGET_S = 0.05
MAX_SKIPS_PER_STEP = 5


class App:
    def __init__(self, hw, log):
        self.hw = hw
        self.log = log
        self.cfg = None
        self.display = None
        self.renderer = None
        self.store = None
        self.playlist = None
        self.rtc = None
        self.pool = None
        self.web = None
        self.prepared = None  # name of the photo waiting in the back buffer
        self.next_switch = 0
        self.lit = None
        self.skipped = set()
        self.library_changed = False
        self.message = None
        self.last_ntp = None
        self.last_wifi_try = None
        self.last_schedule = None
        self.last_card_check = 0
        self.card_lost_at = None  # when the card stopped answering, or None
        self.card_fault = ""
        self.last_usb_check = None
        self.lent = None  # to a computer over USB: "offered", then "taken"
        self.usb_served = False  # the card has been lent since USB was connected

    # ---- startup -------------------------------------------------------

    def start(self):
        hw, log = self.hw, self.log
        hw.watchdog_start(WATCHDOG_S)
        root = self._mount_sd()
        log.attach(root + "/frame.log")
        log("frame starting")
        self.cfg, problems = config.load(root + "/frame.toml")
        for p in problems:
            log("config: " + p)
        cfg = self.cfg
        self.display = hw.make_display(cfg.panel, cfg.orientation)
        w, h = geometry.screen_size(cfg.orientation)
        self.renderer = Renderer(hw.displayio, hw.bitmaptools, hw.jpegio, w, h)
        self._init_clock()
        self.store = PhotoStore(root, jpeginfo.inspect, on_change=self._on_library_change)
        try:
            self.store.prepare()
        except OSError as e:
            log("store: cannot prepare folders (%s)" % e)
        try:
            names = self._list_photos()
        except OSError as e:
            log("store: cannot list photos (%s)" % e)
            names = []
        self.playlist = library.Playlist(
            names, shuffle=cfg.order == "random",
            key=self._photo_date if cfg.order == "date" else None)
        log("%d photos" % len(self.playlist))
        self._network(hw.monotonic())
        self._apply_schedule(hw.monotonic(), force=True)

    def _mount_sd(self):
        shown = False
        while True:
            self.hw.feed()
            try:
                return self.hw.mount_sd()
            except OSError as e:
                if not shown:
                    self.log("sd: not mounted (%s); retrying" % e)
                    shown = True
                self.hw.boot_message("Insert the photo card")
                self.hw.sleep(SD_RETRY_S)

    def _init_clock(self):
        try:
            self.rtc = self.hw.rtc()
            t = self.rtc.read() if self.rtc else None
        except Exception as e:
            self.log("rtc: unavailable (%s)" % e)
            self.rtc, t = None, None
        if t is None:
            self.log("rtc: no valid time")
            return
        self.hw.set_utc(schedule.epoch_from_tuple(*t))
        self.log("rtc: time set from RTC")

    def _network(self, now):
        cfg = self.cfg
        if not cfg.wifi_ssid:
            return
        self.last_wifi_try = now
        self.hw.feed()
        try:
            self.pool = self.hw.wifi_connect(cfg.wifi_ssid, cfg.wifi_password)
        except Exception as e:
            self.pool = None
            self.log("wifi: not connected (%s)" % e)
            return
        self.hw.feed()
        self.log("wifi: connected, address %s" % self.hw.address())
        self._sync_time(now)
        self._start_web()

    def _sync_time(self, now):
        from frame import sntp
        for server in self.cfg.ntp_server:
            self.hw.feed()  # each one can take seconds to time out
            try:
                t = sntp.query(self.pool, server)
                break
            except Exception as e:
                self.log("ntp: %s failed (%s)" % (server, e))
        else:
            return
        self.last_ntp = now
        self.hw.set_utc(t)
        days = t // schedule.DAY
        y, mo, d = schedule.civil_from_days(days)
        secs = t - days * schedule.DAY
        if self.rtc is not None:
            try:
                self.rtc.write(y, mo, d, secs // 3600, secs // 60 % 60, secs % 60,
                               schedule.weekday(days))
            except Exception as e:
                self.log("rtc: write failed (%s)" % e)
        self.log("ntp: time is %04d-%02d-%02d %02d:%02d UTC, from %s" % (
            y, mo, d, secs // 3600, secs // 60 % 60, server))

    def _start_web(self):
        if self.web is not None or self.card_lost_at is not None:
            return
        if not self.cfg.web_password:
            self.log("web: disabled (no web_password)")
            return
        from frame.httpd import HttpServer
        from frame.web import WebUI
        try:
            server = HttpServer(self.pool, WebUI(self.store, self.cfg.web_password, log=self.log),
                                port=getattr(self.hw, "web_port", 80),
                                host=getattr(self.hw, "web_host", "0.0.0.0"), log=self.log,
                                clock=self.hw.monotonic)
            server.start()
        except Exception as e:
            self.log("web: cannot start (%s)" % e)
            return
        self.web = server
        self.log("web: http://%s:%d/" % (self.hw.address(), server.port)
                 if server.port != 80 else "web: http://%s/" % self.hw.address())

    def _on_library_change(self):
        self.library_changed = True

    # ---- loop ------------------------------------------------------------

    def run(self):
        while True:
            if not self.step():
                self.hw.sleep(IDLE_SLEEP_S)

    def step(self):
        """One pass of the main loop. Returns True if it did real work."""
        hw = self.hw
        hw.feed()
        now = hw.monotonic()
        busy = self._poll_web()
        self._check_card(now)
        self._share_card(now)
        if self.library_changed and self.card_lost_at is None:
            self._update_library()
        self._apply_schedule(now)
        self._maintain_network(now)
        if not self.lit or self.card_lost_at is not None:
            return busy
        if self.prepared is None:
            # Decoding right after a switch hides its seconds inside the
            # slide interval. At boot the first photo is due at once.
            self._prepare_next()
            busy = True
        if self.prepared is not None and hw.monotonic() >= self.next_switch:
            self.display.show_back()
            self.message = None
            self.next_switch = hw.monotonic() + self.cfg.seconds_per_photo
            self.prepared = None
            busy = True
        return busy

    def _photo_date(self, name):
        return self.store.dates.get(name, "")

    def _list_photos(self):
        """The photo names, with their dates read if they are played by date.
        Raises OSError if the card can't be read."""
        names = self.store.names()
        if self.cfg.order != "date":
            return names
        t0 = self.hw.monotonic()
        sources = {"photo": 0, "name": 0, "file": 0}
        read = 0
        for name in names:
            if name in self.store.dates:
                continue
            self.hw.feed()
            read += 1
            try:
                sources[self.store.read_date(name)] += 1
            except OSError as e:
                if not self.hw.card_ok():
                    raise
                # One damaged file must not cost the others their order.
                self.store.dates[name] = ""
                self.log("dates: cannot read %s (%s)" % (name, e))
        if read:
            # The last count is the photos most likely to be out of order.
            self.log("dates: %d photos in %.1fs (%d dated by the photo, %d by name, "
                     "%d by the file's date)" % (read, self.hw.monotonic() - t0, sources["photo"],
                                                 sources["name"], sources["file"]))
        return names

    def _update_library(self):
        try:
            names = self._list_photos()
        except OSError as e:
            self.log("store: cannot list photos (%s)" % e)
            self.last_card_check = None
            return
        self.library_changed = False
        self.skipped = set()
        self.playlist.update(names)
        self.log("library: %d photos" % len(self.playlist))

    def _check_card(self, now):
        """Remount a card that has stopped answering, for as long as it takes."""
        if self.last_card_check is not None and now - self.last_card_check < CARD_CHECK_S:
            return
        self.last_card_check = now
        self.hw.feed()
        if self.card_lost_at is None:
            if self.hw.card_ok():
                return
            self._lose_card(now, "stopped answering")
        self.hw.feed()
        try:
            root = self.hw.remount_sd()
        except (OSError, RuntimeError) as e:
            self.log("card: cannot mount (%s); retrying" % e)
            self._card_message()
            return
        self.hw.feed()
        lost, self.card_lost_at = self.card_lost_at, None
        self.log.attach(root + "/frame.log")
        self.log("card: %s; mounted again after %ds" % (self.card_fault, self.hw.monotonic() - lost))
        self._reread_card()
        if self.pool is not None:
            self._start_web()

    def _lose_card(self, now, fault):
        self.card_lost_at = now
        self.card_fault = fault
        self.lent = None
        self.store.lent = self.usb_served = False
        self.log("card: " + fault)
        self.log.detach()
        # An open download or upload would hold a file on the old mount.
        self._stop_web()

    def _reread_card(self):
        if self.message is not None:
            self.message = None
            self.next_switch = 0  # replace the message at once
        self.library_changed = True
        self.store.dates.clear()

    def _share_card(self, now):
        """Lend the card to a computer connected over USB, until it ejects the
        drive. Meanwhile the slideshow goes on, but nothing here may write."""
        if self.card_lost_at is not None or (
                self.last_usb_check is not None and now - self.last_usb_check < USB_CHECK_S):
            return
        self.last_usb_check = now
        hw = self.hw
        connected = hw.usb_connected()
        if self.lent is None:
            if not connected:
                self.usb_served = False
            elif not self.usb_served and hw.lend_card():
                # Once per connection. After an eject the frame keeps the
                # card, or the drive would come straight back.
                self.usb_served = self.store.lent = True
                self.lent = "offered"
                self.log.detach()
                self.log("usb: lent the card to the computer")
            return
        if self.lent == "offered" and connected:
            # Not taken yet looks the same as ejected, so wait for it.
            if hw.computer_has_card():
                self.lent = "taken"
            return
        try:
            if not hw.take_card_back():
                return
        except OSError as e:
            self._lose_card(now, "cannot mount after USB (%s)" % e)
            self.last_card_check = None
            return
        self.lent = None
        self.store.lent = False
        self.log.attach(self.store.root + "/frame.log")
        self.log("usb: the computer has let go of the card")
        self._reread_card()

    def _card_message(self):
        text = "Can't read the photo card\nUnplug the frame, then plug it back in"
        if text != self.message:
            self.message = text
            self.display.show_message(text)

    def _stop_web(self):
        if self.web is None:
            return
        try:
            self.web.stop()
        except Exception:
            pass
        self.web = None

    def _poll_web(self):
        if self.web is None:
            return False
        try:
            return self.web.poll(WEB_BUDGET_S)
        except Exception as e:
            self.log("web: stopped after error (%s)" % e)
            self._stop_web()
            return False

    def _prepare_next(self):
        for _ in range(MAX_SKIPS_PER_STEP):
            name = self.playlist.next()
            if name is None or len(self.skipped) >= len(self.playlist):
                self._no_photos()
                return
            if name in self.skipped:
                continue
            self.hw.feed()
            t0 = self.hw.monotonic()
            try:
                info, plan = self.renderer.render(self.store.photo_path(name), self.display.back,
                                                  self.cfg.portrait_mode)
            except RenderError as e:
                if not self.hw.card_ok():
                    self.last_card_check = None  # the card is at fault, not the photo
                    return
                self.skipped.add(name)
                self.log("skip %s: %s" % (name, e))
                continue
            finally:
                self.hw.feed()
            self.log("ready %s %dx%d o%d 1/%d %.2fx in %.1fs" % (
                name, info.width, info.height, info.orientation, 1 << plan.shift,
                plan.scale, self.hw.monotonic() - t0))
            self.prepared = name
            return

    def _no_photos(self):
        addr = self.hw.address() if self.web is not None else None
        text = "No photos to show"
        if self.lent:
            text += "\nCopy some to the photos folder, then eject the drive"
        elif addr:
            text += "\nAdd some at http://%s/" % addr
        if text != self.message:
            self.message = text
            self.display.show_message(text)
            self.log(text.replace("\n", " - "))
        self.next_switch = self.hw.monotonic() + SD_RETRY_S

    def _apply_schedule(self, now, force=False):
        if not force and self.last_schedule is not None and now - self.last_schedule < SCHEDULE_CHECK_S:
            return
        self.last_schedule = now
        on = schedule.display_on_at(self.hw.utc(), self.cfg)
        if on != self.lit:
            self.lit = on
            self.display.set_brightness(self.cfg.brightness if on else 0.0)
            self.log("display %s" % ("on" if on else "off (schedule)"))

    def _maintain_network(self, now):
        if not self.cfg.wifi_ssid:
            return
        if self.pool is not None and not self.hw.wifi_connected():
            self.log("wifi: connection lost")
            self.pool = None
            self._stop_web()
        if self.pool is None:
            if self.last_wifi_try is None or now - self.last_wifi_try >= WIFI_RETRY_S:
                self._network(now)
            return
        if self.last_ntp is None or now - self.last_ntp >= NTP_EVERY_S:
            self.last_ntp = now  # one attempt per period even if it fails
            self._sync_time(now)
