"""Threshold parsing, source selection and band classification."""

import unittest

import bands

VALID = {
    "thresholds": {
        "low": 70,
        "high": 180,
        "veryLow": 54,
        "veryHigh": 250,
        "glucoseYMax": 400,
        "targetLow": None,
        "targetHigh": None,
    }
}
FULL = dict(
    VALID,
    thresholds=dict(
        VALID["thresholds"], targetLow=95, targetHigh=120
    ),
)


class Parse(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(bands.parse(VALID)["band"], (54, 70, 180, 250))
        self.assertIsNone(bands.parse(VALID)["target"])
        self.assertEqual(bands.parse(FULL)["target"], (95, 120))

    def test_missing(self):
        for payload in ({}, {"thresholds": None}, {"other": 1}, [], None):
            self.assertIsNone(bands.parse(payload))
        self.assertIsNone(bands.parse({"thresholds": {"low": 70, "high": 180}}))

    def test_malformed(self):
        base = dict(VALID["thresholds"])
        for change in (
            {"low": "many"},
            {"high": None},
            {"veryLow": [54]},
            {"veryHigh": True},
        ):
            self.assertIsNone(bands.parse({"thresholds": {**base, **change}}))

    def test_numeric_strings_accepted(self):
        base = dict(VALID["thresholds"])
        parsed = bands.parse({"thresholds": {**base, "low": "70", "high": "180"}})
        self.assertEqual(parsed["band"], (54, 70, 180, 250))

    def test_out_of_order(self):
        base = dict(VALID["thresholds"])
        self.assertIsNone(bands.parse({"thresholds": {**base, "low": 300}}))
        self.assertIsNone(bands.parse({"thresholds": {**base, "veryHigh": 100}}))
        self.assertIsNone(bands.parse({"thresholds": {**base, "veryLow": 70}}))

    def test_out_of_range(self):
        base = dict(VALID["thresholds"])
        self.assertIsNone(bands.parse({"thresholds": {**base, "low": 20}}))
        self.assertIsNone(bands.parse({"thresholds": {**base, "high": 900}}))

    def test_bad_target(self):
        base = dict(FULL["thresholds"])
        self.assertIsNone(
            bands.parse({"thresholds": {**base, "targetLow": 130, "targetHigh": 120}})[
                "target"
            ]
        )
        self.assertIsNone(
            bands.parse({"thresholds": {**base, "targetLow": "95", "targetHigh": 1}})[
                "target"
            ]
        )


class Cache(unittest.TestCase):
    def test_roundtrip(self):
        parsed = bands.parse(FULL)
        flat = dict(
            zip(
                ("veryLow", "low", "high", "veryHigh", "targetLow", "targetHigh"),
                (*parsed["band"], *parsed["target"]),
            )
        )
        self.assertEqual(bands.cache({"thresholds": flat}), parsed)
        self.assertEqual(bands.cache({"thresholds": dict(flat, low="70")})["band"],
                         (54.0, 70.0, 180.0, 250.0))
        self.assertEqual(bands.cache({"thresholds": dict(flat, high="junk")}), None)
        self.assertEqual(bands.cache({}), None)
        self.assertEqual(bands.cache({"thresholds": "junk"}), None)


class Custom(unittest.TestCase):
    def test_bounds(self):
        self.assertEqual(bands.custom({}), (70, 180))
        self.assertEqual(bands.custom({"low": 60, "high": 200}), (60, 200))
        for bad in ({"low": 700, "high": 750}, {"low": 200, "high": 100},
                    {"low": 70.5, "high": 180}, {"low": "70", "high": 180}):
            self.assertEqual(bands.custom(bad), (70, 180))


class Effective(unittest.TestCase):
    def test_default_nocturne(self):
        applied = bands.effective({})
        self.assertEqual(applied["source"], "nocturne")
        self.assertEqual((applied["low"], applied["high"]), (70, 180))
        # Without a sync the fixed clinical defaults still show extremes.
        self.assertEqual(applied["veryLow"], 54)
        self.assertEqual(applied["veryHigh"], 250)

    def test_server_band(self):
        parsed = bands.parse(VALID)
        flat = dict(
            zip(("veryLow", "low", "high", "veryHigh"), parsed["band"])
        )
        applied = bands.effective({"thresholds": flat})
        self.assertEqual(applied["veryLow"], 54)
        self.assertEqual(applied["veryHigh"], 250)
        self.assertTrue(applied["server"])

    def test_target_used(self):
        parsed = bands.parse(FULL)
        flat = dict(
            zip(
                ("veryLow", "low", "high", "veryHigh", "targetLow", "targetHigh"),
                (*parsed["band"], *parsed["target"]),
            )
        )
        applied = bands.effective(
            {"thresholds": flat, "threshold_source": "target"}
        )
        self.assertEqual(applied["source"], "target")
        self.assertEqual((applied["low"], applied["high"]), (95, 120))
        self.assertEqual(applied["veryLow"], 54)

    def test_target_fallback(self):
        applied = bands.effective({"threshold_source": "target"})
        self.assertEqual(applied["source"], "nocturne")
        self.assertEqual((applied["low"], applied["high"]), (70, 180))

    def test_custom(self):
        applied = bands.effective(
            {"threshold_source": "custom", "low": 60, "high": 220}
        )
        self.assertEqual(applied["source"], "custom")
        self.assertEqual((applied["low"], applied["high"]), (60, 220))
        self.assertEqual(applied["veryLow"], 54)

    def test_unknown_source(self):
        self.assertEqual(
            bands.effective({"threshold_source": "nonsense"})["source"], "nocturne"
        )


class Classify(unittest.TestCase):
    def setUp(self):
        self.applied = bands.effective(
            {
                "thresholds": {
                    "veryLow": 54,
                    "low": 70,
                    "high": 180,
                    "veryHigh": 250,
                }
            }
        )

    def test_edges(self):
        # Same cut points as the Nocturne chart: <veryLow, <low, <=high,
        # <=veryHigh, else.
        expected = [
            (39, "very_low"),
            (53.9, "very_low"),
            (54, "low"),
            (69.5, "low"),
            (70, "normal"),
            (70.5, "normal"),
            (180, "normal"),
            (180.5, "high"),
            (250, "high"),
            (250.5, "very_high"),
            (600, "very_high"),
        ]
        for value, want in expected:
            self.assertEqual(bands.classify(value, self.applied), want, value)

    def test_extremes_without_server(self):
        applied = bands.effective({})
        self.assertEqual(bands.classify(30, applied), "very_low")
        self.assertEqual(bands.classify(400, applied), "very_high")

    def test_custom_below_verylow_disables_it(self):
        applied = bands.effective(
            {"threshold_source": "custom", "low": 45, "high": 220}
        )
        self.assertIsNone(applied["veryLow"])
        self.assertEqual(bands.classify(30, applied), "low")

    def test_state(self):
        self.assertEqual(bands.state(None, self.applied), "unknown")
        self.assertEqual(bands.state(100, self.applied), "normal")


if __name__ == "__main__":
    unittest.main()
