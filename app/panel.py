"""Ubuntu AppIndicator and scale-aware GTK rendering."""

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_foreign("cairo")
from gi.repository import AyatanaAppIndicator3 as App
from gi.repository import Gdk, GdkPixbuf, GLib
from gi.repository import Gtk as Gtk


class Tray:
    def __init__(self, menu):
        self.obj = App.Indicator.new_with_path(
            "nocturne-ubuntu-widget",
            "nocturne-drop",
            App.IndicatorCategory.APPLICATION_STATUS,
            str(Path(__file__).resolve().parent),
        )
        self.obj.set_title("Nocturne Glucose")
        self.obj.set_menu(menu)
        self.update("…")
        self.obj.set_status(App.IndicatorStatus.ACTIVE)
        # GNOME may miss the first label while registering the indicator.
        self.flip = False
        GLib.timeout_add(1550, self.remind)
        GLib.timeout_add_seconds(45, self.heartbeat)

    def remind(self):
        self.flip = not self.flip
        self.obj.set_label(self.label + ("\u200b" if self.flip else ""), "")
        return False

    def heartbeat(self):
        self.remind()
        return True

    def update(self, label):
        self.label = label
        self.obj.set_label(label, "")

    def close(self):
        self.obj.set_status(App.IndicatorStatus.PASSIVE)


def render(svg, scale):
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.connect(
        "size-prepared", lambda obj, w, h: obj.set_size(w * scale, h * scale)
    )
    loader.write(svg.encode())
    loader.close()
    return loader.get_pixbuf()


def draw(image, svg, scale):
    pix = render(svg, scale)
    image.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(pix, scale, None))
