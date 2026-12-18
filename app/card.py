"""Presentation of source SGV data. No interpolation across gaps or trend prediction."""

import math
import re
from datetime import datetime
from html import escape
from typing import NamedTuple

import bands
import i18n
from i18n import tr

WIDTH, HEIGHT = 308, 202
STALE = 300
WINDOW = 7200
HOURS = (1, 2, 3, 6)
ARROWS = {
    "DoubleUp": "↑↑",
    "SingleUp": "↑",
    "FortyFiveUp": "↗",
    "Flat": "→",
    "FortyFiveDown": "↘",
    "SingleDown": "↓",
    "DoubleDown": "↓↓",
    "TripleUp": "↑↑↑",
    "TripleDown": "↓↓↓",
}
MINT = "#69e3c3"
WHITE = "#f1f8fb"
FAINT = "#a6b8c8"

def drop_state(points, fresh, error, pref):
    """The panel state name of the last reading, independent of display units."""
    if not fresh or error or not points or not points[-1].mg:
        return "unknown"
    return bands.state(points[-1].mg, bands.effective(pref))


def icon_of(level):
    """The AppIndicator icon suffix for a state name."""
    return level.replace("_", "-")


class Sample(NamedTuple):
    ts: float
    mg: float
    arrow: str

    @property
    def mmol(self):
        return self.mg / 18.0


def decode(rows, now):
    if not isinstance(rows, list):
        raise ValueError("Unexpected response")
    points = {}
    for row in rows:
        if not isinstance(row, dict) or str(row.get("type", "sgv")).lower() != "sgv":
            continue
        try:
            ts = float(row["date"]) / 1000

        except (ValueError, TypeError, KeyError, OverflowError):
            continue
        if not math.isfinite(ts) or ts <= 0:
            continue
        if ts > now + 60:
            raise ValueError("Clock skew")
        try:
            mg = float(row["sgv"])
        except (ValueError, TypeError, KeyError, OverflowError):
            mg = 0
        # Nightscout SGV codes below 40 can represent sensor status.
        if not math.isfinite(mg) or not 40 <= mg <= 600:
            mg = 0
        points.setdefault(
            ts, Sample(ts, mg, ARROWS.get(str(row.get("direction", "")), ""))
        )
    return sorted(points.values())


def clock(ts, day=False):
    return datetime.fromtimestamp(ts).strftime("%d.%m %H:%M" if day else "%H:%M")


def fmt(v, mgdl=False):
    if mgdl:
        return str(round(v * 18))
    if not i18n.RU:
        return "%.1f" % v
    return ("%.1f" % v).replace(".", ",")


def fmt_signed(v, mgdl=False):
    return ("+" if v >= 0 else "−") + fmt(abs(v), mgdl)


def span(pref):
    """The chart window in seconds, from the chosen period."""
    hours = pref.get("hours")
    # A real int only: `True == 1` and `2.0 in HOURS` must not slip through,
    # because the window feeds integer ranges in graph().
    if type(hours) is int and hours in HOURS:
        return hours * 3600
    return WINDOW


def delta(points, mgdl=False):
    """Change over the last 5–15 minutes, only from two valid readings."""
    if len(points) < 2:
        return ""
    last = points[-1]
    if not last.mg:
        return ""
    older = [p for p in points if 300 <= last.ts - p.ts <= 960 and p.mg]
    if not older:
        return ""
    diff = last.mg - older[-1].mg
    # fmt takes mmol/L and converts when the display unit is mg/dL.
    text = fmt_signed(diff / 18, mgdl)
    # A flat reading shows no change rather than "±0.0" noise.
    if set(text) <= {"+", "−", "0", ".", ","}:
        return ""
    return "Δ " + text


def describe(points, now, error="", mgdl=False):
    p = points[-1] if points else None
    age = now - p.ts if p else 0
    if not p:
        return "—", "", error or tr("No readings"), "", False
    when = clock(
        p.ts,
        age >= 86400
        or datetime.fromtimestamp(p.ts).date() != datetime.fromtimestamp(now).date(),
    )
    if age < -60:
        return "—", "", tr("Check system time"), "", False
    if age >= STALE or not p.mg:
        reason = error or (
            tr("No recent readings") if age >= STALE else tr("No CGM value")
        )
        return "—", "", reason, when, False
    status = error or (
        tr("Just now") if age < 60 else tr("{} min ago").format(int(age // 60))
    )
    return fmt(p.mmol, mgdl), p.arrow, status, when, True


def units(mgdl):
    return tr("mg/dL") if mgdl else tr("mmol/L")


PANEL_LABELS = {
    "very_low": "Very low",
    "low": "Low",
    "high": "High",
    "very_high": "Very high",
}


def tray_text(state, error, level="unknown"):
    value, arrow, status, when, fresh = state
    if not fresh:
        return "— " + (when if when else "")
    label = (value + " " + arrow).rstrip()
    if error:
        return label + " !"
    if level in PANEL_LABELS:
        return label + " · " + tr(PANEL_LABELS[level])
    return label


# Characters XML 1.0 forbids in text nodes. html.escape() leaves them as-is
# and librsvg then refuses the whole document, so a stray control byte in a
# label must never reach the markup.
ILLEGAL_XML = re.compile(
    "[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]"
)


def text(x, y, s, size=12, color=WHITE, weight=400, anchor="start", font="Ubuntu"):
    s = ILLEGAL_XML.sub("\ufffd", str(s))
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{font}" '
        f'font-size="{size}" font-weight="{weight}" fill="{color}">{escape(s)}</text>'
    )


def graph(points, now, live, mgdl=False, window=WINDOW, applied=None, fade=MINT):
    left, right, top, bottom = 19, 254, 113, 171
    start = now - window
    visible = [p for p in points if start <= p.ts <= now + 60]
    valid = [p for p in visible if p.mg]
    applied = applied or {}
    out = []
    if not valid:
        out.append(
            text(
                154,
                146,
                tr("No readings in this period"),
                13,
                FAINT,
                400,
                "middle",
            )
        )
        return "".join(out)
    low = min(p.mmol for p in valid)
    high = max(p.mmol for p in valid)
    step = max(1, math.ceil((high - low + 0.5) / 2))
    center = round((high + low) / 2)
    while center - step > low - 0.1 or center + step < high + 0.1:
        step += 1
    lower = max(0, center - step)
    upper = lower + step * 2

    def xx(t):
        return min(right, left + (right - left) * (t - start) / window)

    def yy(v):
        return bottom - (v - lower) * (bottom - top) / (upper - lower)

    for v in (upper, upper - step, lower):
        y = yy(v)
        out.append(
            f'<path d="M{left} {y}H{right}" stroke="#344653" stroke-dasharray="3 4"/>'
        )
        out.append(text(289, y + 4, str(v * 18 if mgdl else v), 11, FAINT, 400, "end"))
    target = applied.get("target")
    if target and target[0] != target[1]:
        y0, y1 = yy(target[0]), yy(target[1])
        out.append(
            f'<rect x="{left}" y="{min(y0, y1):.2f}" width="{right - left}" '
            f'height="{abs(y1 - y0):.2f}" fill="{WHITE}" opacity=".06"/>'
        )
        for y in (y0, y1):
            out.append(
                f'<path d="M{left} {y:.2f}H{right}" stroke="{FAINT}" '
                'stroke-dasharray="2 4" opacity=".55"/>'
            )
    # One clock mark per hour, or every second hour over long periods.
    spacing = 3600 if window <= 10800 else 7200
    ticks = list(range(0, window + 1, spacing))
    for i, offset in enumerate(ticks):
        anchor = "start" if i == 0 else "end" if i == len(ticks) - 1 else "middle"
        out.append(
            text(xx(start + offset), 190, clock(start + offset), 11, FAINT, 400, anchor)
        )

    def color_of(p):
        return bands.COLORS[bands.state(p.mg, applied)] if applied else FAINT

    segment = []

    def line(seg):
        if not seg:
            return
        if len(seg) == 1:
            out.append(
                f'<circle cx="{xx(seg[0].ts):.2f}" cy="{yy(seg[0].mmol):.2f}" r="1.7" fill="{color_of(seg[0])}"/>'
            )
            return
        if live:
            under = (
                f"M{xx(seg[0].ts):.2f},{bottom}L"
                + "L".join(f"{xx(p.ts):.2f},{yy(p.mmol):.2f}" for p in seg)
                + f"L{xx(seg[-1].ts):.2f},{bottom}Z"
            )
            out.append(f'<path d="{under}" fill="url(#fade)" opacity=".8"/>')
        for i in range(len(seg) - 1):
            a, b = seg[i], seg[i + 1]
            out.append(
                f'<path d="M{xx(a.ts):.2f},{yy(a.mmol):.2f}L{xx(b.ts):.2f},{yy(b.mmol):.2f}" '
                f'fill="none" stroke="{color_of(a)}" stroke-width="2.1" stroke-linecap="round"/>'
            )

    for p in visible:
        if not p.mg or (segment and p.ts - segment[-1].ts > STALE):
            line(segment)
            segment = []
        if p.mg:
            segment.append(p)
    line(segment)
    last = valid[-1]
    if live:
        out.append(
            f'<circle cx="{xx(last.ts):.2f}" cy="{yy(last.mmol):.2f}" r="4.25" '
            f'fill="{color_of(last)}" stroke="#11212d" stroke-width="1.5"/>'
        )
    return "".join(out)


def card(
    points,
    now,
    state,
    error="",
    pinned=False,
    login=False,
    mgdl=False,
    label="",
    pref=None,
    change="",
):
    number, arrow, status, when, fresh = state
    applied = bands.effective(pref or {})
    level = (
        bands.state(points[-1].mg, applied)
        if fresh and not error and points and points[-1].mg
        else "unknown"
    )
    color = bands.COLORS[level]
    last = points[-1] if points else None
    out = [
        f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}">
    <defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="{color}" stop-opacity=".2"/><stop offset="1" stop-color="{color}" stop-opacity="0"/></linearGradient></defs>
    <rect x=".5" y=".5" width="307" height="201" rx="19" fill="#12212e" stroke="#394a58"/>
    <circle cx="23" cy="24" r="4" fill="{color}"/>''',
        text(35, 29, label or "Nocturne", 15, WHITE, 600),
        '<path d="M271 24h13" stroke="#a6b8c8" stroke-linecap="round" stroke-width="2"/>',
        f'<path d="M235 16h10m-8 0v7l-3 4h12l-3-4v-7m-3 11v5" fill="none" stroke="{MINT if pinned else FAINT}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>',
    ]
    if login:
        out.append(
            text(
                19,
                77,
                status
                if status != tr("Sign in to Nocturne")
                else tr("Connect Nocturne"),
                16,
                WHITE,
                600,
            )
        )
        out.append(text(19, 103, tr("Read-only access to glucose"), 13, FAINT))
        out.append(
            '<rect x="18" y="137" width="272" height="45" rx="12" fill="#69e3c3"/>'
        )
        out.append(text(154, 165, tr("Continue  →"), 15, "#11212d", 600, "middle"))
        out.append("</svg>")
        return "".join(out)
    if fresh:
        out.append(text(17, 83, number, 48, WHITE, 700))
        ax = 20 + round(28 * len(number)) - (10 if not mgdl else 0)
        out.append(
            text(
                ax,
                80,
                arrow,
                20 if len(arrow) < 3 else 13,
                color,
                600,
                "start",
                "DejaVu Sans",
            )
        )
        if change:
            out.append(text(ax + (22 if len(arrow) < 3 else 52), 80, change, 13, FAINT))
        out.append(text(289, 60, units(mgdl), 13, FAINT, 400, "end"))
        out.append(
            text(
                289,
                83,
                (when + " · " + status) if not error else status,
                12,
                color,
                500,
                "end",
            )
        )
    else:
        out.extend(
            [
                text(18, 73, number, 36, FAINT, 600),
                text(289, 59, status, 14, color, 500, "end"),
                text(
                    289,
                    82,
                    tr("Last reading at ") + when if when else "Nocturne",
                    12,
                    FAINT,
                    400,
                    "end",
                ),
            ]
        )
    out.append(
        graph(
            points,
            now,
            fresh and not error,
            mgdl,
            span(pref or {}),
            applied,
            color,
        )
    )
    out.append("</svg>")
    return "".join(out)
