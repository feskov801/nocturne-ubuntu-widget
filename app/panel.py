"""Ubuntu AppIndicator and scale-aware GTK rendering.

The AyatanaAppIndicator GIR binding is preferred; when the typelib is not
installed, the same libayatana-appindicator3 calls are bound through ctypes.
"""

from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
try:
    # The GIR draw path maps cairo objects through PyGObject; without
    # python3-gi-cairo the same calls bind through ctypes below.
    gi.require_foreign("cairo")
    CAIRO = True
except ImportError:
    CAIRO = False
try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as App
except (ValueError, ImportError):
    App = None
from gi.repository import Gdk, GdkPixbuf, GLib
from gi.repository import Gtk as Gtk


if App is not None:

    class Tray:
        def __init__(self, menu):
            self.obj = App.Indicator.new_with_path(
                "nocturne-ubuntu-widget",
                "nocturne-drop-unknown",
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

        def update(self, label, level="unknown"):
            if level != getattr(self, "level", None):
                self.obj.set_icon_full("nocturne-drop-" + level, "Nocturne Glucose")
                self.level = level
            self.label = label
            self.obj.set_label(label, "")

        def close(self):
            self.obj.set_status(App.IndicatorStatus.PASSIVE)

else:
    import ctypes as ctypes

    VOID, STR, INT = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int

    def bind(library, method, result, *args):
        function = getattr(ctypes.CDLL(library), method)
        function.argtypes = args
        function.restype = result
        return function

    _new = bind("libayatana-appindicator3.so.1", "app_indicator_new_with_path", VOID, STR, STR, INT, STR)
    _set_status = bind("libayatana-appindicator3.so.1", "app_indicator_set_status", None, VOID, INT)
    _set_label = bind("libayatana-appindicator3.so.1", "app_indicator_set_label", None, VOID, STR, STR)
    _set_menu = bind("libayatana-appindicator3.so.1", "app_indicator_set_menu", None, VOID, VOID)
    _set_icon = bind("libayatana-appindicator3.so.1", "app_indicator_set_icon_full", None, VOID, STR, STR)
    _set_title = bind("libayatana-appindicator3.so.1", "app_indicator_set_title", None, VOID, STR)
    _surface = bind("libgdk-3.so.0", "gdk_cairo_surface_create_from_pixbuf", VOID, VOID, INT, VOID)
    _put = bind("libgtk-3.so.0", "gtk_image_set_from_surface", None, VOID, VOID)
    _release = bind("libcairo.so.2", "cairo_surface_destroy", None, VOID)

    def pointer(obj):
        extract = ctypes.pythonapi.PyCapsule_GetPointer
        extract.restype = VOID
        extract.argtypes = [ctypes.py_object, STR]
        return extract(obj.__gpointer__, None)

    class Tray:
        def __init__(self, menu):
            self.obj = _new(
                b"nocturne-ubuntu-widget",
                b"nocturne-drop-unknown",
                0,
                str(Path(__file__).resolve().parent).encode(),
            )
            _set_title(self.obj, b"Nocturne Glucose")
            _set_menu(self.obj, pointer(menu))
            self.update("…")
            _set_status(self.obj, 1)
            # GNOME may miss the first label while registering the indicator.
            self.flip = False
            GLib.timeout_add(1550, self.remind)
            GLib.timeout_add_seconds(45, self.heartbeat)

        def remind(self):
            self.flip = not self.flip
            _set_label(self.obj, (self.label + ("\u200b" if self.flip else "")).encode(), b"")
            return False

        def heartbeat(self):
            self.remind()
            return True

        def update(self, label, level="unknown"):
            if level != getattr(self, "level", None):
                _set_icon(self.obj, ("nocturne-drop-" + level).encode(), b"Nocturne Glucose")
                self.level = level
            self.label = label
            _set_label(self.obj, label.encode(), b"")

        def close(self):
            _set_status(self.obj, 0)


def render(svg, scale):
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.connect(
        "size-prepared", lambda obj, w, h: obj.set_size(w * scale, h * scale)
    )
    loader.write(svg.encode())
    loader.close()
    return loader.get_pixbuf()


if App is None or not CAIRO:
    if App is not None:
        import ctypes as ctypes

        VOID, STR, INT = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int

        def bind(library, method, result, *args):
            function = getattr(ctypes.CDLL(library), method)
            function.argtypes = args
            function.restype = result
            return function

        _surface = bind("libgdk-3.so.0", "gdk_cairo_surface_create_from_pixbuf", VOID, VOID, INT, VOID)
        _put = bind("libgtk-3.so.0", "gtk_image_set_from_surface", None, VOID, VOID)
        _release = bind("libcairo.so.2", "cairo_surface_destroy", None, VOID)

        def pointer(obj):
            extract = ctypes.pythonapi.PyCapsule_GetPointer
            extract.restype = VOID
            extract.argtypes = [ctypes.py_object, STR]
            return extract(obj.__gpointer__, None)

    def draw(image, svg, scale):
        pix = render(svg, scale)
        buf = _surface(pointer(pix), scale, None)
        try:
            _put(pointer(image), buf)
        finally:
            _release(buf)

else:

    def draw(image, svg, scale):
        pix = render(svg, scale)
        image.set_from_surface(Gdk.cairo_surface_create_from_pixbuf(pix, scale, None))
