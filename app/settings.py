"""User preferences; OAuth secrets are handled separately by libsecret."""

import json
import math
import os
import time
from pathlib import Path

import bands
import card
from connection import normalize
from gi.repository import GLib
from i18n import LANGUAGES, tr
from panel import Gtk

ROOT = Path(GLib.get_user_config_dir())
# An alternate path keeps several checkouts separate; it is never required.
PREF = Path(
    os.environ.get("NOCTURNE_WIDGET_CONFIG")
    or ROOT / "nocturne-ubuntu-widget" / "settings.json"
)
AUTOSTART = ROOT / "autostart" / "nocturne-ubuntu-widget.desktop"
DESKTOP = Path("/usr/share/applications/nocturne-ubuntu-widget.desktop")

SOURCE_NAMES = {
    "nocturne": "Nocturne thresholds",
    "target": "Personal target range",
    "custom": "Custom thresholds",
}


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        # Integers too large for a float, e.g. 10**400 in settings.json.
        return False


def read_config():
    """Preferences from disk, with every field type-checked.

    A truncated, hand-edited or hostile settings.json must never crash
    startup, painting or the dialog: wrongly typed or out-of-range values
    are dropped and the default applies instead.
    """
    try:
        data = json.loads(PREF.read_text())
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    pref = {}
    site = data.get("site")
    if isinstance(site, str) and site:
        try:
            pref["site"] = normalize(site)
        except ValueError:
            pass
    label = data.get("label")
    if isinstance(label, str):
        pref["label"] = label[:64]
    if data.get("language") in ("system", *LANGUAGES):
        pref["language"] = data["language"]
    if data.get("threshold_source") in bands.SOURCES:
        pref["threshold_source"] = data["threshold_source"]
    for key in ("mgdl", "pinned", "visible"):
        if isinstance(data.get(key), bool):
            pref[key] = data[key]
    hours = data.get("hours")
    if type(hours) is int and hours in card.HOURS:
        pref["hours"] = hours
    for key in ("x", "y"):
        if _finite(data.get(key)):
            pref[key] = data[key]
    for key in ("low", "high"):
        value = data.get(key)
        if type(value) is int and bands.RANGE[0] <= value <= bands.RANGE[1]:
            pref[key] = value
    thresholds = data.get("thresholds")
    # targetLow/targetHigh are legitimately null when the server reports no
    # personal target; only genuinely malformed values reject the cache.
    if (
        isinstance(thresholds, dict)
        and thresholds
        and all(value is None or _finite(value) for value in thresholds.values())
    ):
        pref["thresholds"] = thresholds
    synced = data.get("thresholds_time")
    if _finite(synced) and 0 < synced < time.time() + 86400:
        pref["thresholds_time"] = synced
    return pref


def applied_line(pref):
    """The thresholds actually used for colouring, with their source."""
    applied = bands.effective(pref)
    mgdl = pref.get("mgdl", False)
    line = "%s: %s–%s %s · %s" % (
        tr("Applied"),
        card.fmt(applied["low"] / 18, mgdl),
        card.fmt(applied["high"] / 18, mgdl),
        card.units(mgdl),
        tr(SOURCE_NAMES[applied["source"]]),
    )
    if applied["server"]:
        when = pref.get("thresholds_time")
        if when:
            try:
                line += " · " + tr("Synced") + " " + card.clock(when)
            except (OverflowError, OSError, ValueError):
                # An unrepresentable timestamp must not break the dialog.
                pass
    else:
        line += " · " + tr("Not synced")
    return line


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
    site = pref.get("site")
    url.set_text(site if isinstance(site, str) else "")
    label = Gtk.Entry(
        max_length=12, placeholder_text="Nocturne", activates_default=True
    )
    name = pref.get("label")
    label.set_text(name if isinstance(name, str) else "")
    units = Gtk.ComboBoxText()
    for unit in ("mmol/L", "mg/dL"):
        units.append_text(tr(unit))
    units.set_active(1 if pref.get("mgdl") is True else 0)
    language = Gtk.ComboBoxText()
    for code, display in [
        ("system", tr("Follow Ubuntu")),
        ("en", "English"),
        ("ru", "Русский"),
    ]:
        language.append(code, display)
    choice = pref.get("language")
    if not language.set_active_id(choice if isinstance(choice, str) else "system"):
        language.set_active_id("system")
    period = Gtk.ComboBoxText()
    for hours in card.HOURS:
        period.append(str(hours), tr(f"{hours} hours" if hours > 1 else "1 hour"))
    hours = pref.get("hours")
    period.set_active(
        card.HOURS.index(hours) if type(hours) is int and hours in card.HOURS else 1
    )
    source = Gtk.ComboBoxText()
    for code in bands.SOURCES:
        source.append(code, tr(SOURCE_NAMES[code]))
    chosen = pref.get("threshold_source")
    source.set_active_id(chosen if chosen in bands.SOURCES else "nocturne")
    # Manual bounds stay canonical in mg/dL across repeated unit toggles.
    saved = list(bands.custom(pref))
    spins = [Gtk.SpinButton(), Gtk.SpinButton()]
    changing = False

    def show(values):
        nonlocal changing
        changing = True
        mgdl = units.get_active() == 1
        for spin, value in zip(spins, values):
            spin.set_digits(0 if mgdl else 1)
            spin.set_range(40 if mgdl else 2.2, 600 if mgdl else 33.3)
            spin.set_increments(1 if mgdl else 0.1, 10 if mgdl else 1)
            spin.set_value(value if mgdl else round(value / 18, 1))
            spin.set_numeric(True)
        changing = False

    def change_units(combo):
        # Show what would be saved: `saved` follows the spin edits, so the
        # displayed value and the dialog result cannot diverge.
        show(saved if source.get_active_id() == "custom" else display())
        custom_changed()

    def display():
        """The bounds currently in force, shown read-only when not custom."""
        applied = bands.effective(pref)
        return [applied["low"], applied["high"]]

    def custom_changed(*_):
        custom = source.get_active_id() == "custom"
        for spin in spins:
            spin.set_sensitive(custom)

    def change_bound(spin, index):
        if not changing:
            factor = 1 if units.get_active() == 1 else 18
            saved[index] = round(spin.get_value() * factor)

    for i, spin in enumerate(spins):
        spin.connect("value-changed", change_bound, i)
    units.connect("changed", change_units)
    source.connect("changed", lambda combo: (custom_changed(), show(display() if combo.get_active_id() != "custom" else saved)))
    custom_changed()
    show(saved)
    rows = [
        ("Server address", url),
        ("Display name (optional)", label),
        ("Language", language),
        ("Display units", units),
        ("Chart period", period),
        ("Threshold source", source),
    ]
    for i, (name, field) in enumerate(rows):
        grid.attach(Gtk.Label(label=tr(name), xalign=0), 0, i, 1, 1)
        grid.attach(field, 1, i, 1, 1)
    info = Gtk.Label(label=applied_line(pref), xalign=0)
    info.get_style_context().add_class("dim-label")
    grid.attach(info, 0, 6, 2, 1)
    for i, (name, field) in enumerate(
        [("Lower limit", spins[0]), ("Upper limit", spins[1])], start=7
    ):
        grid.attach(Gtk.Label(label=tr(name), xalign=0), 0, i, 1, 1)
        grid.attach(field, 1, i, 1, 1)
    legend = Gtk.Box(spacing=12)
    for key in ("very_low", "low", "normal", "high", "very_high", "unknown"):
        item = Gtk.Label()
        item.set_markup(
            f'<span foreground="{bands.COLORS[key]}">●</span> {tr(bands.LABELS[key])}'
        )
        legend.pack_start(item, False, False, 0)
    grid.attach(legend, 0, 9, 2, 1)
    auto = Gtk.CheckButton(label=tr("Start when I sign in"))
    auto.set_active(AUTOSTART.exists())
    auto.set_sensitive(DESKTOP.exists())
    grid.attach(auto, 0, 10, 2, 1)
    forget = Gtk.CheckButton(label=tr("Forget current server on this computer"))
    if pref.get("site"):
        grid.attach(forget, 0, 11, 2, 1)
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
    grid.attach(note, 0, 12, 2, 1)
    dialog.show_all()
    try:
        while dialog.run() == Gtk.ResponseType.OK:
            try:
                site = "" if forget.get_active() else normalize(url.get_text())
            except ValueError:
                note.set_text(tr("Use an HTTPS address without a path or token."))
                url.grab_focus()
                continue
            for spin in spins:
                spin.update()
            if saved[0] >= saved[1]:
                note.set_text(tr("The lower limit must be below the upper limit."))
                spins[0].grab_focus()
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
            hours = card.HOURS[period.get_active()]
            return (
                site,
                label.get_text().strip(),
                units.get_active() == 1,
                forget.get_active(),
                language.get_active_id(),
                source.get_active_id(),
                *saved,
                hours,
            )
    finally:
        dialog.destroy()
