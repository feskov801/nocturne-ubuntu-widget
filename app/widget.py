#!/usr/bin/python3
import fcntl
import json
import os
import signal
import threading
import time

import card
import connection
from gi.repository import Gio, GLib
from i18n import tr
from panel import Gdk, Gtk, Tray, draw
from settings import PREF, configure, read_config

TITLE = "Nocturne Glucose"
os.umask(0o077)


class Widget:
    def __init__(self):
        self.data = []
        self.issue = tr("Connecting…")
        self.busy = False
        self.signing = False
        self.auth_url = None
        self.needs_login = False
        self.next_refresh = 0
        self.last_full = 0
        self.last_draw = None
        self.last_tick = time.time()
        self.pending_save = 0
        self.stopped = False
        self.configuring = False
        self.start_login_if_needed = False
        self.pref = read_config()
        self.client = None
        self.cancel = threading.Event()
        if self.pref.get("site"):
            self.client = connection.Client(self.pref["site"])
        else:
            self.issue = tr("Set up your server")
            self.needs_login = True
        self.win = w = Gtk.Window(title=TITLE)
        w.set_name("GlucoseCard")
        w.set_default_size(card.WIDTH, card.HEIGHT)
        w.set_decorated(False)
        w.set_resizable(False)
        w.set_skip_taskbar_hint(True)
        w.set_skip_pager_hint(True)
        w.set_accept_focus(False)
        w.set_focus_on_map(False)
        w.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        w.stick()
        visual = w.get_screen().get_rgba_visual()
        if visual:
            w.set_visual(visual)
        css = Gtk.CssProvider()
        css.load_from_data(
            b"#GlucoseCard, #GlucoseCard decoration {background: transparent; box-shadow:none; border:none;}"
        )
        Gtk.StyleContext.add_provider_for_screen(
            w.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )
        self.image = Gtk.Image()
        w.add(self.image)
        w.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        w.connect("button-press-event", self.press)
        w.connect("delete-event", self.hide)
        w.connect("configure-event", self.moved)
        w.connect("query-tooltip", self.tooltip)
        w.set_has_tooltip(True)
        self.menu = Gtk.Menu()

        def add(label, func=None):
            m = Gtk.MenuItem.new_with_label(label)
            if func is not None:
                m.connect("activate", lambda *_: func())
            else:
                m.set_sensitive(False)
            self.menu.append(m)
            return m

        self.summary = add(TITLE)
        self.status = add(tr("Connecting…"))
        self.menu.append(Gtk.SeparatorMenuItem())
        self.toggle_item = add(tr("Hide widget"), self.toggle)
        self.pin_item = add(tr("Keep above windows"), self.pin)
        self.reset_item = add(tr("Move to top right"), self.reset)
        self.menu.append(Gtk.SeparatorMenuItem())
        self.sync_item = add(tr("Refresh now"), self.refresh)
        add(tr("Open Nocturne"), self.open_site)
        add(tr("Settings…"), self.configure)
        self.login_item = add(tr("Connect Nocturne"), self.sign_in)
        self.menu.append(Gtk.SeparatorMenuItem())
        add(tr("Quit"), self.quit)
        self.menu.show_all()
        self.tray = Tray(self.menu)
        self.place()
        self.apply_pin()
        self.paint()
        self.visible(self.pref.get("visible", True) or not self.client)
        self.tick()
        GLib.timeout_add_seconds(2, self.tick)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self.quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, self.quit)
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            self.bus.signal_subscribe(
                "org.freedesktop.login1",
                "org.freedesktop.login1.Manager",
                "PrepareForSleep",
                "/org/freedesktop/login1",
                None,
                Gio.DBusSignalFlags.NONE,
                self.resume,
            )
        except GLib.Error:
            pass

    def resume(self, bus, sender, path, iface, sig, params):
        if not params.unpack()[0]:
            if not self.needs_login:
                self.next_refresh = self.last_full = 0
            self.tick()

    def place(self):
        d = Gdk.Display.get_default()
        r = (d.get_primary_monitor() or d.get_monitor(0)).get_workarea()
        x = self.pref.get("x", r.x + r.width - card.WIDTH - 16)
        y = self.pref.get("y", r.y + 16)
        if not any(
            self.inside(d.get_monitor(i).get_workarea(), x, y)
            for i in range(d.get_n_monitors())
        ):
            x, y = r.x + r.width - card.WIDTH - 16, r.y + 16
        self.win.move(x, y)

    @staticmethod
    def inside(r, x, y):
        return (
            r.x <= x <= r.x + r.width - card.WIDTH
            and r.y <= y <= r.y + r.height - card.HEIGHT
        )

    def reset(self):
        self.pref.pop("x", None)
        self.pref.pop("y", None)
        self.place()
        self.visible(True)
        self.win.present()

    def moved(self, w, event):
        if w.get_visible():
            self.pref.update(x=event.x, y=event.y)
            if self.pending_save:
                GLib.source_remove(self.pending_save)
            self.pending_save = GLib.timeout_add(450, self.save)
        return False

    def save(self):
        self.pending_save = 0
        try:
            tmp = PREF.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.pref))
            tmp.replace(PREF)
        except OSError:
            pass
        return False

    def hide(self, *args):
        self.visible(False)
        return True

    def visible(self, on):
        self.toggle_item.set_label(tr("Hide widget") if on else tr("Show widget"))
        self.pref["visible"] = on
        if on:
            self.place()
            self.win.show_all()
        else:
            self.win.hide()
        self.save()

    def toggle(self):
        self.visible(not self.win.get_visible())

    def apply_pin(self):
        flag = self.pref.get("pinned", False)
        self.win.set_keep_above(flag)
        self.pin_item.set_label(tr("Unpin widget") if flag else tr("Pin above windows"))

    def pin(self):
        self.pref["pinned"] = not self.pref.get("pinned", False)
        self.apply_pin()
        self.save()
        self.paint()

    def tooltip(self, w, x, y, keyboard, tip):
        if y < 45 and x >= 258:
            s = tr("Hide to panel")
        elif y < 45 and x >= 218:
            s = self.pin_item.get_label()
        elif self.needs_login or self.signing:
            s = tr("Double-click to connect Nocturne")
        else:
            s = tr("Double-click to open Nocturne\nRight-click for options")
        tip.set_text(s)
        return True

    def press(self, w, e):
        if (
            e.button == 1
            and 18 <= e.x <= 290
            and 137 <= e.y <= 182
            and (self.needs_login or self.signing)
        ):
            if e.type == Gdk.EventType.BUTTON_PRESS:
                self.sign_in()
            return True
        if e.button == 3:
            self.menu.popup_at_pointer(e)
        elif e.button == 1:
            if e.type == Gdk.EventType.DOUBLE_BUTTON_PRESS:
                if e.y >= 45 or e.x < 218:
                    if self.needs_login or self.signing:
                        self.sign_in()
                    else:
                        self.open_site()
            elif e.y < 45 and e.x >= 258:
                self.hide()
            elif e.y < 45 and e.x >= 218:
                self.pin()
            else:
                w.begin_move_drag(1, int(e.x_root), int(e.y_root), e.time)
        return True

    def browse(self, url):
        try:
            Gio.AppInfo.launch_default_for_uri(url, None)
        except GLib.Error:
            self.issue = tr("Could not open browser")
            self.paint()

    def open_site(self):
        if self.client:
            self.browse(self.client.site)
        else:
            self.configure()

    def configure(self):
        # The modal dialog runs a nested GTK loop. Do not start a parallel poll.
        if self.signing:
            self.cancel.set()
            self.signing = False
            self.auth_url = None
            self.needs_login = True
            self.issue = tr("Sign in to Nocturne")
        self.configuring = True
        try:
            result = configure(self.win, self.pref)
        finally:
            self.configuring = False
        if result is None:
            self.paint()
            return
        site, label, mgdl, forget = result
        if forget and self.client:
            try:
                self.client.forget()
            except GLib.Error:
                self.issue = tr("Keyring locked")
                self.paint()
                return
        changed = site != self.pref.get("site") or forget
        self.pref.update(site=site, label="" if forget else label, mgdl=mgdl)
        self.last_draw = None
        if changed:
            self.client = connection.Client(site) if site else None
            self.data = []
            self.last_full = self.next_refresh = 0
            self.needs_login = not site
            self.busy = False
            self.issue = tr("Connecting…") if site else tr("Set up your server")
        self.start_login_if_needed = bool(changed and site and not forget)
        self.visible(True)
        self.tick()

    def sign_in(self):
        if not self.client:
            self.configure()
            return
        if self.signing:
            if self.auth_url:
                self.browse(self.auth_url)
            return
        if self.busy:
            return
        self.cancel = cancel = threading.Event()
        client = self.client
        self.signing = True
        self.data = []
        self.issue = tr("Opening Nocturne…")
        self.paint()

        def worker():
            try:
                client.login(
                    lambda url, code, expiry: GLib.idle_add(
                        self.prompt, cancel, url, code
                    ),
                    cancel,
                )
                GLib.idle_add(self.signed, cancel, "")
            except connection.AuthError as e:
                GLib.idle_add(self.signed, cancel, str(e))
            except Exception:
                GLib.idle_add(self.signed, cancel, tr("Sign-in failed"))

        threading.Thread(target=worker, daemon=True).start()

    def prompt(self, cancel, url, code):
        if cancel.is_set():
            return False
        self.auth_url = url
        self.issue = tr("Device code  ") + code
        self.paint()
        self.browse(url)
        return False

    def signed(self, cancel, error):
        if cancel.is_set():
            return False
        self.auth_url = None
        self.signing = False
        self.issue = error
        self.needs_login = bool(error)
        self.next_refresh = time.time() + 30 if error else 0
        self.last_full = 0
        self.tick()
        return False

    def refresh(self):
        if self.busy or self.signing or not self.client or self.configuring:
            return
        self.busy = True
        client = self.client
        full = (
            not self.data
            or time.time() - self.last_full >= 600
            or time.time() - self.data[-1].ts > 480
        )

        def worker():
            try:
                rows = client.read_entries(150 if full else 12)
                samples = card.decode(rows, time.time())
                GLib.idle_add(self.received, client, samples, full, "", False)
            except connection.AuthError as e:
                GLib.idle_add(self.received, client, [], False, str(e), True)
            except (ValueError, TypeError, KeyError):
                GLib.idle_add(
                    self.received, client, [], False, tr("Invalid data"), False
                )
            except GLib.Error:
                GLib.idle_add(
                    self.received, client, [], False, tr("Keyring locked"), False
                )
            except Exception:
                GLib.idle_add(self.received, client, [], False, tr("Offline"), False)

        threading.Thread(target=worker, daemon=True).start()

    def received(self, client, points, full, error, auth):
        if client is not self.client:
            return False
        now = time.time()
        self.busy = False
        self.needs_login = auth
        self.issue = error
        self.next_refresh = float("inf") if auth else now + 30
        if not error:
            if full or not points:
                self.data = points
                self.last_full = now
            else:
                merged = {p.ts: p for p in self.data if p.ts >= now - card.WINDOW}
                merged.update({p.ts: p for p in points})
                self.data = sorted(merged.values())
        elif auth or error == tr("Invalid data"):
            self.data = []
        self.paint()
        auto_login = self.start_login_if_needed
        self.start_login_if_needed = False
        if auth and auto_login and not self.configuring:
            self.sign_in()
        return False

    def tick(self):
        now = time.time()
        if abs(now - self.last_tick) > 12:
            if not self.needs_login:
                self.next_refresh = self.last_full = 0
        self.last_tick = now
        self.paint()
        if now >= self.next_refresh:
            self.refresh()
        return True

    def paint(self):
        now = time.time()
        mgdl = self.pref.get("mgdl", False)
        label = self.pref.get("label", "") or "Nocturne"
        state = card.describe(self.data, now, self.issue, mgdl)
        scale = self.win.get_scale_factor()
        pinned = self.pref.get("pinned", False)
        key = (
            state,
            self.issue,
            pinned,
            scale,
            int(now // 60),
            id(self.data),
            self.needs_login,
            self.signing,
        )
        if self.last_draw == key:
            return
        self.last_draw = key
        val, arrow, status, when, live = state
        self.summary.set_label(
            f"{label}   {val} {arrow} {card.units(mgdl)}" if live else TITLE
        )
        self.status.set_label(" · ".join(filter(None, [when, status])))
        self.tray.update(card.tray_text(state, self.issue))
        self.login_item.set_label(
            tr("Approve in browser") if self.signing else tr("Connect Nocturne…")
        )
        self.login_item.set_visible(self.needs_login or self.signing)
        draw(
            self.image,
            card.card(
                self.data,
                now,
                state,
                self.issue,
                pinned,
                self.signing or self.needs_login,
                mgdl,
                label,
            ),
            scale,
        )

    def quit(self, *_):
        if not self.stopped:
            self.stopped = True
            self.cancel.set()
            self.save()
            self.tray.close()
            Gtk.main_quit()
        return False


if __name__ == "__main__":
    PREF.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = open(PREF.parent / ".running", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(0)
    GLib.set_prgname("nocturne-ubuntu-widget")
    GLib.set_application_name(TITLE)
    app = Widget()
    if not app.client:
        GLib.idle_add(app.configure)
    Gtk.main()
