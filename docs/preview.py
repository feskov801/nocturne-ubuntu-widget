"""Generate documentation from fictional readings, using the actual card renderer."""

from datetime import datetime
import math
from pathlib import Path

import bands
import card
from panel import render

now = datetime(2026, 1, 1, 14, 30).timestamp()
pref = {
    "thresholds": {
        "veryLow": 54,
        "low": 70,
        "high": 180,
        "veryHigh": 250,
        "targetLow": None,
        "targetHigh": None,
    },
    "thresholds_time": now - 120,
}
for mgdl, name in [(False, "mmol"), (True, "mgdl")]:
    points = []
    for i in range(120):
        value = (
            110
            + 28 * math.exp(-(((i - 39) / 17) ** 2))
            + 4 * math.sin(i / 5)
            + 1.8 * math.sin(i / 2.5)
            + max(0, i - 102) * 0.75
        )
        points.append(card.Sample(now - (120 - i) * 60, round(value), "→"))
    state = card.describe(points, now, mgdl=mgdl)
    change = card.delta(points, mgdl)
    svg = card.card(points, now, state, mgdl=mgdl, pref=pref, change=change)
    render(svg, 2).savev(str(Path(__file__).with_name(name + ".png")), "png", [], [])

# A strip of the panel drops: colour, inner shape and label carry the state.
pref["thresholds"]["targetLow"] = pref["thresholds"]["targetHigh"] = None
strip = ['<svg xmlns="http://www.w3.org/2000/svg" width="606" height="120">']
strip.append('<rect width="606" height="120" fill="#1d1d1d"/>')
for i, (key, caption) in enumerate(
    [
        ("very_low", "Very low"),
        ("low", "Below range"),
        ("normal", "In range"),
        ("high", "Above range"),
        ("very_high", "Very high"),
        ("unknown", "Unavailable"),
    ]
):
    icon = Path(__file__).parent.parent / "app" / ("nocturne-drop-" + key.replace("_", "-") + ".svg")
    mark = bands.COLORS[key]
    inner = icon.read_text()
    inner = inner.replace('width="24" height="24" ', "")
    strip.append(
        f'<g transform="translate({16 + i * 94},18)">{inner.replace("<svg ", "<svg width=\"48\" height=\"48\" ")}</g>'
        f'<circle cx="{40 + i * 94}" cy="92" r="5" fill="{mark}"/>'
        f'<text x="{48 + i * 94}" y="96" font-family="Ubuntu" font-size="12" fill="#eee">{caption}</text>'
    )
strip.append("</svg>")
render("".join(strip), 2).savev(
    str(Path(__file__).with_name("drops.png")), "png", [], []
)
