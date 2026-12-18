"""Presentation of source SGV data. No interpolation across gaps or trend prediction."""

import math
from datetime import datetime
from html import escape
from typing import NamedTuple

from i18n import RU, tr

WIDTH, HEIGHT = 308, 202
STALE = 300
WINDOW = 7200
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
AMBER = "#ffca79"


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
    if not RU:
        return "%.1f" % v
    return ("%.1f" % v).replace(".", ",")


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


def tray_text(state, error):
    value, arrow, status, when, fresh = state
    if not fresh:
        return "— " + (when if when else "")
    return (value + " " + arrow).rstrip() + (" !" if error else "")


def text(x, y, s, size=12, color=WHITE, weight=400, anchor="start", font="Ubuntu"):
    return (
        f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{font}" '
        f'font-size="{size}" font-weight="{weight}" fill="{color}">{escape(s)}</text>'
    )


def graph(points, now, live, mgdl=False):
    left, right, top, bottom = 19, 254, 113, 171
    start = now - WINDOW
    visible = [p for p in points if start <= p.ts <= now + 60]
    valid = [p for p in visible if p.mg]
    out = []
    if not valid:
        out.append(
            text(
                154,
                146,
                tr("No readings in the last two hours"),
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
        return min(right, left + (right - left) * (t - start) / WINDOW)

    def yy(v):
        return bottom - (v - lower) * (bottom - top) / (upper - lower)

    for v in (upper, upper - step, lower):
        y = yy(v)
        out.append(
            f'<path d="M{left} {y}H{right}" stroke="#344653" stroke-dasharray="3 4"/>'
        )
        out.append(text(289, y + 4, str(v * 18 if mgdl else v), 11, FAINT, 400, "end"))
    for i, anchor in enumerate(("start", "middle", "end")):
        out.append(
            text(
                xx(start + 3600 * i),
                190,
                clock(start + 3600 * i),
                11,
                FAINT,
                400,
                anchor,
            )
        )
    color = MINT if live else "#94a6b6"
    segment = []

    def line(seg):
        if not seg:
            return
        coords = [f"{xx(p.ts):.2f},{yy(p.mmol):.2f}" for p in seg]
        if len(seg) == 1:
            out.append(
                f'<circle cx="{xx(seg[0].ts)}" cy="{yy(seg[0].mmol)}" r="1.7" fill="{color}"/>'
            )
            return
        path = "M" + " L".join(coords)
        if live:
            out.append(
                f'<path d="{path} V{bottom} H{xx(seg[0].ts)}Z" fill="url(#fade)"/>'
            )
        out.append(
            f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>'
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
            f'<circle cx="{xx(last.ts)}" cy="{yy(last.mmol)}" r="4.25" fill="{color}" stroke="#11212d" stroke-width="1.5"/>'
        )
    return "".join(out)


def card(points, now, state, error="", pinned=False, login=False, mgdl=False, label=""):
    number, arrow, status, when, fresh = state
    color = MINT if fresh and not error else AMBER
    out = [
        f'''<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}">
    <defs><linearGradient id="fade" x2="0" y2="1"><stop stop-color="{MINT}" stop-opacity=".22"/><stop offset="1" stop-color="{MINT}" stop-opacity="0"/></linearGradient></defs>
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
    out.append(graph(points, now, fresh and not error, mgdl))
    out.append("</svg>")
    return "".join(out)
