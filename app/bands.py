"""Glucose bands: the thresholds Nocturne sends, and the state of a reading.

Distinctions kept from the server side (ChartThresholdsBuilder):
- low/high colour the chart;
- veryLow/veryHigh are the extreme edges, not a colouring range;
- targetLow/targetHigh are the personal target of the active profile;
- alert rules are server-side notifications, never read here.

All thresholds are mg/dL, as the API returns them.
"""

import math

# Fixed clinical band from Nocturne, the fallback until the server supplies
# its own values: very-low 54, low 70, high 180, very-high 250 mg/dL.
DEFAULTS = (54, 70, 180, 250)
RANGE = (40, 600)

COLORS = {
    "very_low": "#e02b34",
    "low": "#ff646d",
    "normal": "#51df97",
    "high": "#ffb340",
    "very_high": "#ff7a1f",
    "unknown": "#a2afbf",
}
# The legend names the five states in the settings dialog.
LABELS = {
    "very_low": "Very low",
    "low": "Below range",
    "normal": "In range",
    "high": "Above range",
    "very_high": "Very high",
    "unknown": "Unavailable",
}

SOURCES = ("nocturne", "target", "custom")


def number(value):
    """A finite number inside the plausible glucose range, or None."""
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        # OverflowError: integers too large for a float, as in "1e400"
        # written into settings.json or sent by a hostile server.
        return None
    return value if math.isfinite(value) and RANGE[0] <= value <= RANGE[1] else None


def parse(payload):
    """Validate a thresholds object from current-therapy-state or dashboard.

    Returns {"band": (veryLow, low, high, veryHigh), "target": (low, high) or
    None}, or None when the thresholds are missing, malformed or inconsistent —
    the caller then keeps its last cached values.
    """
    if not isinstance(payload, dict):
        return None
    t = payload.get("thresholds")
    if not isinstance(t, dict):
        return None
    edges = tuple(number(t.get(k)) for k in ("veryLow", "low", "high", "veryHigh"))
    if None in edges or not edges[0] < edges[1] < edges[2] < edges[3]:
        return None
    target = (number(t.get("targetLow")), number(t.get("targetHigh")))
    if None in target or target[0] > target[1]:
        target = None
    return {"band": edges, "target": target}


def cache(pref):
    """The last thresholds the server reported, restored from preferences."""
    if not isinstance(pref.get("thresholds"), dict):
        return None
    try:
        return parse(
            {
                "thresholds": {
                    k: pref["thresholds"].get(k)
                    for k in ("veryLow", "low", "high", "veryHigh", "targetLow", "targetHigh")
                }
            }
        )
    except (TypeError, ValueError, AttributeError):
        return None


def custom(pref):
    """Manually set colouring bounds in mg/dL, or the default band."""
    low, high = pref.get("low", DEFAULTS[1]), pref.get("high", DEFAULTS[2])
    if type(low) is int and type(high) is int and RANGE[0] <= low < high <= RANGE[1]:
        return low, high
    return DEFAULTS[1], DEFAULTS[2]


def effective(pref):
    """The band actually applied, with its source and the server data flag.

    The source follows the user's choice: Nocturne chart thresholds by
    default, then the personal target when the server reports one, then
    manual bounds. The extreme edges always come from the server when it
    provided them, whatever the colouring source.
    """
    server = cache(pref)
    band = server["band"] if server else DEFAULTS
    source = pref.get("threshold_source")
    if source not in SOURCES:
        source = "nocturne"
    low, high = band[1], band[2]
    if source == "custom":
        low, high = custom(pref)
    elif source == "target":
        if server and server["target"]:
            low, high = server["target"]
        else:
            # No valid personal target on the server: fall back to the
            # Nocturne band and say so, rather than guessing a narrow range.
            source = "nocturne"
    return {
        "source": source,
        "low": low,
        "high": high,
        "veryLow": band[0] if band[0] < low else None,
        "veryHigh": band[3] if band[3] > high else None,
        "target": server["target"] if server else None,
        "server": bool(server),
    }


def classify(value, applied):
    """The state of one mg/dL reading, mirroring the Nocturne chart colours.

    Cut points match the Nocturne chart exactly: below veryLow, below low, up
    to and including high, up to and including veryHigh, else.
    """
    if applied["veryLow"] is not None and value < applied["veryLow"]:
        return "very_low"
    if value < applied["low"]:
        return "low"
    if value <= applied["high"]:
        return "normal"
    if applied["veryHigh"] is not None and value > applied["veryHigh"]:
        return "very_high"
    return "high"


def state(value, applied):
    """The state of a valid reading, or grey when there is none."""
    if value is None:
        return "unknown"
    return classify(value, applied)
