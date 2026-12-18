"""Generate documentation from fictional readings, using the actual card renderer."""

from datetime import datetime
import math
from pathlib import Path
import card
from panel import render

now = datetime(2026, 1, 1, 14, 30).timestamp()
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
    svg = card.card(points, now, state, mgdl=mgdl)
    render(svg, 2).savev(str(Path(__file__).with_name(name + ".png")), "png", [], [])
