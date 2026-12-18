"""User preferences; OAuth secrets are handled separately by libsecret."""

import json
from pathlib import Path

from connection import normalize
from gi.repository import GLib
from i18n import tr
from panel import Gtk

ROOT = Path(GLib.get_user_config_dir())
PREF = ROOT / "nocturne-ubuntu-widget" / "settings.json"
AUTOSTART = ROOT / "autostart" / "nocturne-ubuntu-widget.desktop"
DESKTOP = Path("/usr/share/applications/nocturne-ubuntu-widget.desktop")


def read_config():
    try:
        data = json.loads(PREF.read_text())
        if not isinstance(data, dict):
            return {}
        if data.get("site"):
            data["site"] = normalize(data["site"])
        return data
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def configure(parent, pref):
    dialog = Gtk.Dialog(title="Nocturne Glucose", transient_for=parent, modal=True)
    dialog.set_resizable(False)
    dialog.add_button(tr("Cancel"), Gtk.ResponseType.CANCEL)
    dialog.add_button(tr("Save"), Gtk.ResponseType.OK).get_style_context().add_class(
        "suggested-action"
    )
    dialog.set_default_response(Gtk.ResponseType.OK)
    grid = Gtk.Grid(margin=22, row_spacing=12, column_spacing=20)
    dialog.get_content_area().add(grid)
    url = Gtk.Entry(
        width_chars=37,
        placeholder_text="https://nocturne.example.org",
        activates_default=True,
    )
    url.set_text(pref.get("site", ""))
    label = Gtk.Entry(
        max_length=12, placeholder_text="Nocturne", activates_default=True
    )
    label.set_text(pref.get("label", ""))
    units = Gtk.ComboBoxText()
    for name in ("mmol/L", "mg/dL"):
        units.append_text(tr(name))
    units.set_active(int(pref.get("mgdl", False)))
    for i, (name, field) in enumerate(
        [
            ("Server address", url),
            ("Display name (optional)", label),
            ("Display units", units),
        ]
    ):
        grid.attach(Gtk.Label(label=tr(name), xalign=0), 0, i, 1, 1)
        grid.attach(field, 1, i, 1, 1)
    auto = Gtk.CheckButton(label=tr("Start when I sign in"))
    auto.set_active(AUTOSTART.exists())
    auto.set_sensitive(DESKTOP.exists())
    grid.attach(auto, 0, 3, 2, 1)
    forget = Gtk.CheckButton(label=tr("Forget current server on this computer"))
    if pref.get("site"):
        grid.attach(forget, 0, 4, 2, 1)
        forget.connect("toggled", lambda b: url.set_sensitive(not b.get_active()))
    note = Gtk.Label(
        label=tr(
            "Only glucose readings are requested. Tokens stay in the system keyring."
        ),
        xalign=0,
        wrap=True,
        max_width_chars=52,
    )
    note.get_style_context().add_class("dim-label")
    grid.attach(note, 0, 5, 2, 1)
    dialog.show_all()
    try:
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                site = "" if forget.get_active() else normalize(url.get_text())
            except ValueError:
                note.set_text(tr("Use an HTTPS address without a path or token."))
                url.grab_focus()
                continue
            if DESKTOP.exists() and auto.get_active() != AUTOSTART.exists():
                try:
                    if auto.get_active():
                        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
                        AUTOSTART.write_text(DESKTOP.read_text())
                    else:
                        AUTOSTART.unlink(missing_ok=True)
                except OSError:
                    auto.set_active(AUTOSTART.exists())
                    note.set_text(tr("Could not update autostart."))
                    continue
            return (
                site,
                label.get_text().strip(),
                units.get_active() == 1,
                forget.get_active(),
            )
    finally:
        dialog.destroy()
