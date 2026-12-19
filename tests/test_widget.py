"""Offline regression tests. No production account or keyring access required."""

import io
import threading
import time
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import bands
import card
import connection
from i18n import RU

NOW = 1700000000


def row(age=0, mg=108, arrow="Flat"):
    return {"date": (NOW - age) * 1000, "sgv": mg, "type": "sgv", "direction": arrow}


class Presentation(unittest.TestCase):
    def test_arrow_unit(self):
        points = card.decode([row(0, 108, "FortyFiveDown")], NOW)
        self.assertEqual(card.describe(points, NOW)[:2], ("6,0" if RU else "6.0", "↘"))
        self.assertEqual(card.describe(points, NOW, mgdl=True)[0], "108")
        self.assertEqual(card.decode([row(arrow="NONE")], NOW)[0].arrow, "")

    def test_stale(self):
        points = card.decode([row()], NOW)
        self.assertTrue(card.describe(points, NOW + 299)[-1])
        new = card.describe(points, NOW + 300)
        self.assertFalse(new[-1])
        self.assertTrue(card.tray_text(new, "").startswith("—"))
        self.assertNotIn("→", card.tray_text(new, ""))

    def test_invalid(self):
        for value in (3, "NaN", None, 888, "not a number"):
            self.assertFalse(
                card.describe(card.decode([row(20, 108), row(0, value)], NOW), NOW)[-1]
            )
        self.assertFalse(card.decode([{"type": "mbg"}], NOW))
        self.assertRaises(ValueError, card.decode, [row(-300)], NOW)

    def test_order_gaps(self):
        points = card.decode([row(0), row(60), row(540), row(600), row(600)], NOW)
        self.assertEqual(len(points), 4)
        self.assertEqual(points[-1].ts, NOW)
        self.assertEqual(card.graph(points, NOW, True).count('stroke-width="2.1"'), 2)

    def test_offline(self):
        points = card.decode([row()], NOW)
        status = card.describe(points, NOW, "Offline")
        self.assertTrue(card.tray_text(status, "Offline").endswith("!"))
        self.assertFalse(card.describe(points, NOW + 302, "Offline")[-1])

    def test_svg(self):
        from panel import render

        for rows, issue, login in (
            ([row()], "", False),
            ([], "Sign in", True),
            ([row(330)], "", False),
        ):
            data = card.decode(rows, NOW)
            svg = card.card(
                data,
                NOW,
                card.describe(data, NOW, issue),
                issue,
                False,
                login,
                label="<x&>",
            )
            self.assertIn("&lt;x&amp;&gt;", svg)
            pix = render(svg, 2)
            self.assertEqual((pix.get_width(), pix.get_height()), (616, 404))

    def test_delta(self):
        points = card.decode([row(600, 100), row(0, 108)], NOW)
        self.assertEqual(card.delta(points), "Δ +0,4" if RU else "Δ +0.4")
        self.assertEqual(card.delta(points, True), "Δ +8")
        self.assertEqual(
            card.delta(card.decode([row(600, 100), row(0, 96)], NOW), True), "Δ −4"
        )
        # Outside the 5–15 minute window there is no change shown.
        for age in (299, 961, 60, 300, 900):
            self.assertEqual(
                bool(card.delta(card.decode([row(age, 100), row(0, 108)], NOW))),
                300 <= age <= 900,
                age,
            )
        self.assertEqual(card.delta(card.decode([row(600, 0), row(0, 108)], NOW)), "")
        self.assertEqual(card.delta([]), "")
        # A flat reading shows no change rather than "±0.0" noise.
        self.assertEqual(card.delta(card.decode([row(600, 108), row(0, 108)], NOW)), "")

    def test_span(self):
        for hours, window in ((1, 3600), (2, 7200), (3, 10800), (6, 21600)):
            self.assertEqual(card.span({"hours": hours}), window)
        for bad in ({}, {"hours": 4}, {"hours": "2"}, {"hours": None}):
            self.assertEqual(card.span(bad), 7200)

    def test_panel_label_tracks_range_independently_of_trend(self):
        for mg, word in [(51, "Very low"), (65, "Low"), (100, ""),
                         (192, "High"), (255, "Very high"), (100, "")]:
            points = card.decode([row(0, mg)], NOW)
            state = card.describe(points, NOW, "", True)
            level = card.drop_state(points, state[-1], "", {})
            suffix = " · " + card.tr(word) if word else ""
            self.assertEqual(card.tray_text(state, "", level), f"{mg} →{suffix}")
            self.assertEqual(card.tray_text(state, "Offline", level), f"{mg} → !")
            stale = card.describe(points, NOW + card.STALE)
            self.assertNotIn("·", card.tray_text(stale, "", level))

    def test_state_icons(self):
        server = {
            "thresholds": {"veryLow": 54, "low": 70, "high": 180, "veryHigh": 250}
        }
        for mg, want in (
            (40, "very_low"),
            (100, "normal"),
            (300, "very_high"),
        ):
            points = card.decode([row(0, mg)], NOW)
            self.assertEqual(
                card.drop_state(points, True, "", {"thresholds": server}), want
            )
            self.assertEqual(card.icon_of(want), want.replace("_", "-"))
        self.assertEqual(
            card.drop_state(card.decode([row(0, 100)], NOW), False, "", {}), "unknown"
        )

    def test_colored_graph(self):
        # Samples within five minutes form one line; beyond that they split.
        points = card.decode([row(1200, 50), row(600, 100), row(0, 200)], NOW)
        near = card.decode([row(120, 50), row(60, 100), row(0, 200)], NOW)
        applied = bands.effective(
            {"thresholds": {"veryLow": 54, "low": 70, "high": 180, "veryHigh": 250}}
        )
        svg = card.graph(near, NOW, True, applied=applied)
        self.assertIn(bands.COLORS["very_low"], svg)
        self.assertIn(bands.COLORS["normal"], svg)
        self.assertIn(bands.COLORS["high"], svg)
        self.assertEqual(svg.count('stroke-width="2.1"'), 2)
        # A gap longer than five minutes splits the line into circles.
        split = card.graph(points, NOW, True, applied=applied)
        self.assertEqual(split.count('stroke-width="2.1"'), 0)
        self.assertEqual(split.count('r="1.7"'), 3)

    def test_target_band(self):
        points = card.decode([row(600, 100), row(0, 110)], NOW)
        applied = bands.effective(
            {
                "thresholds": {
                    "veryLow": 54,
                    "low": 70,
                    "high": 180,
                    "veryHigh": 250,
                    "targetLow": 95,
                    "targetHigh": 120,
                }
            }
        )
        svg = card.graph(points, NOW, True, applied=applied)
        self.assertEqual(svg.count('stroke-dasharray="2 4"'), 2)
        self.assertNotIn('stroke-dasharray="2 4"', card.graph(points, NOW, True))


class Server(unittest.TestCase):
    def setUp(self):
        self.client = connection.Client("https://EXAMPLE.org:443/")
        self.client.load = Mock(return_value={})
        self.client.save = Mock()
        self.client.request = Mock()

    def test_origin(self):
        self.assertEqual(self.client.site, "https://example.org")
        self.assertEqual(
            connection.normalize("https://example.org:8443/"),
            "https://example.org:8443",
        )
        for s in (
            "http://example.org",
            "https://user:pass@example.org",
            "https://example.org/?token=x",
            "https://example.org/path",
            "https://example.org#fragment",
            "https://example.org:99999",
            "https://ex ample.org",
            "file:///tmp/server",
        ):
            self.assertRaises(ValueError, connection.Client, s)

    def test_auth(self):
        self.assertRaises(connection.AuthError, self.client.read_entries, 1)
        self.assertRaises(
            connection.AuthError,
            self.client.store_tokens,
            "id",
            {"scope": "glucose.readwrite"},
        )
        self.client.save.assert_not_called()

    def test_renew(self):
        self.client.load.return_value = {
            "client": "cid",
            "access": "old",
            "refresh": "r",
            "until": 0,
        }
        self.client.request.side_effect = [
            {"access_token": "fresh", "scope": "glucose.read", "refresh_token": "r2"},
            [row()],
        ]
        self.assertEqual(self.client.read_entries(1), [row()])
        self.assertEqual(self.client.save.call_args.args[0]["refresh"], "r2")
        self.client.request.assert_called_with(
            "/api/v1/entries/sgv.json?count=1", token="fresh"
        )

    def test_read_state(self):
        self.client.load.return_value = {
            "client": "cid",
            "access": "old",
            "refresh": "r",
            "until": 0,
        }
        self.client.request.side_effect = [
            {"access_token": "fresh", "scope": "glucose.read"},
            {"thresholds": {"low": 70, "high": 180, "veryLow": 54, "veryHigh": 250}},
        ]
        state = self.client.read_state()
        self.assertIn("thresholds", state)
        self.client.request.assert_called_with(
            "/api/v4/current-therapy-state", token="fresh"
        )

    def test_read_state_server_error(self):
        self.client.load.return_value = {"client": "cid", "access": "a", "until": 9e12}
        self.client.request.side_effect = HTTPError("", 500, "", {}, io.BytesIO(b""))
        self.assertRaises(HTTPError, self.client.read_state)
        self.client.request.side_effect = HTTPError("", 429, "", {}, io.BytesIO(b""))
        self.assertRaises(HTTPError, self.client.read_state)

    def test_legacy_migration(self):
        info = {"client": "cid", "access": "a", "refresh": "r", "until": 9e12}
        import json

        def lookup(schema, attributes, flags=None):
            if schema is connection.LEGACY:
                return json.dumps(info)
            return None

        with (
            patch.object(connection.Secret, "password_lookup_sync", staticmethod(lookup)),
            patch.object(connection.Secret, "password_store_sync") as store,
        ):
            client = connection.Client("https://example.org")
            self.assertEqual(client.load(), info)
            store.assert_called_once()
            self.assertEqual(store.call_args.args[4], json.dumps(info))
        # A second lookup finds the migrated copy without touching legacy.
        with patch.object(
            connection.Secret, "password_lookup_sync", staticmethod(lambda *a: json.dumps(info))
        ):
            self.assertEqual(connection.Client("https://example.org").load(), info)

    def test_unlock_before_connect_skips_browser(self):
        self.client.load.return_value = dict(client="c", access="a", refresh="r", until=0)
        self.client.request.side_effect = [
            {"access_token": "new", "refresh_token": "new-refresh"}, []
        ]
        show = Mock()
        self.client.login(show, threading.Event())
        show.assert_not_called()
        self.assertEqual(self.client.request.call_count, 2)
        self.assertEqual(self.client.save.call_args.args[0]["refresh"], "new-refresh")

    def test_proxy_denial_does_not_replace_login(self):
        self.client.load.return_value = dict(client="c", access="a", refresh="r", until=0)
        self.client.request.side_effect = HTTPError("", 403, "", {}, io.BytesIO(b"<html>"))
        show = Mock()
        with self.assertLogs(level="WARNING"):
            self.assertRaises(HTTPError, self.client.login, show, threading.Event())
        show.assert_not_called()
        self.client.save.assert_not_called()
        self.client.request.assert_called_once()

    def test_explicit_rejection_logs_only_safe_category(self):
        self.client.load.return_value = dict(client="c", access="a", refresh="r", until=0)
        body = b'{"error":"invalid_grant","error_description":"Refresh token has expired.","other":"secret"}'
        self.client.request.side_effect = HTTPError("", 400, "", {}, io.BytesIO(body))
        with self.assertLogs(level="WARNING") as logs:
            self.assertRaises(connection.GrantRejected, self.client.read_entries, 1)
        self.assertIn("expired", logs.output[0])
        self.assertNotIn("secret", str(logs.output))
        self.client.request.assert_called_once()

    def test_device_authorization(self):
        pending = HTTPError(
            "", 400, "", {}, io.BytesIO(b'{"error":"authorization_pending"}')
        )
        self.client.request.side_effect = [
            {"client_id": "abc"},
            {
                "user_code": "DEMO-1234",
                "device_code": "private",
                "expires_in": 300,
                "verification_uri_complete": "https://elsewhere.invalid",
            },
            pending,
            {
                "scope": "glucose.read",
                "access_token": "test",
                "refresh_token": "refresh",
            },
        ]
        show = Mock()
        with patch.object(threading.Event, "wait", return_value=False):
            self.client.login(show, threading.Event())
        show.assert_called_once_with(
            "https://example.org/oauth/device?user_code=DEMO-1234", "DEMO-1234", 300
        )
        self.assertEqual(
            self.client.request.call_args_list[0].args[1]["scope"], "glucose.read"
        )
        self.assertEqual(
            self.client.request.call_args_list[1].args[1]["scope"], "glucose.read"
        )
        self.assertEqual(self.client.save.call_args.args[0]["access"], "test")

    def test_redirect(self):
        self.assertIsNone(
            connection.NoRedirect().redirect_request(
                None, None, 302, "", {}, "https://elsewhere.invalid"
            )
        )

    def test_forget_during_refresh(self):
        client = connection.Client("https://example.org")
        with (
            patch.object(connection.Secret, "password_clear_sync"),
            patch.object(connection.Secret, "password_store_sync") as store,
        ):
            client.forget()
            self.assertRaises(connection.AuthError, client.save, {"access": "dummy"})
            store.assert_not_called()

    def test_forget_clears_legacy_too(self):
        # A surviving legacy record would resurrect the server on the next
        # start, so Forget must remove both schemas, legacy first.
        client = connection.Client("https://example.org")
        with patch.object(connection.Secret, "password_clear_sync") as clear:
            client.forget()
        cleared = [call.args[0] for call in clear.call_args_list]
        self.assertEqual(cleared, [connection.LEGACY, connection.SCHEMA])

    def test_migration_removes_legacy_record(self):
        import json

        info = {"client": "cid", "access": "a", "refresh": "r", "until": 9e12}

        def lookup(schema, attributes, flags=None):
            if schema is connection.LEGACY:
                return json.dumps(info)
            return None

        with (
            patch.object(connection.Secret, "password_lookup_sync", staticmethod(lookup)),
            patch.object(connection.Secret, "password_store_sync"),
            patch.object(connection.Secret, "password_clear_sync") as clear,
        ):
            self.assertEqual(connection.Client("https://example.org").load(), info)
        clear.assert_called_once_with(
            connection.LEGACY, {"origin": "https://example.org"}, None
        )

    def test_sanitize_drops_partial_credentials(self):
        # A token record without a usable expiry must fall back to sign-in
        # instead of raising inside authorized() on every poll.
        self.assertEqual(
            connection.sanitize({"client": "cid", "access": "a", "refresh": "r"}),
            {"client": "cid"},
        )
        self.assertEqual(connection.sanitize({"client": "cid", "until": "soon"}), {"client": "cid"})
        self.assertEqual(connection.sanitize("junk"), {})
        self.assertEqual(
            connection.sanitize({"client": "c", "until": float("nan")}), {"client": "c"}
        )
        self.assertEqual(
            connection.sanitize(
                {"client": "c", "access": "a", "refresh": "r", "until": 9e12}
            ),
            {"client": "c", "access": "a", "refresh": "r", "until": 9e12},
        )
        with patch.object(
            connection.Secret,
            "password_lookup_sync",
            staticmethod(
                lambda *a: '{"client": "c", "access": "a", "refresh": "r", "until": "soon"}'
            ),
        ):
            broken = connection.Client("https://example.org")
            self.assertRaises(connection.AuthError, broken.read_entries, 1)

    def test_store_tokens_rejects_incomplete_response(self):
        for res in (
            {"refresh_token": "r"},
            {"access_token": "a"},
            {"access_token": "", "refresh_token": "r"},
        ):
            self.assertRaises(connection.AuthError, self.client.store_tokens, "id", res)
        self.client.save.assert_not_called()
        # A broken expiry falls back to a sane lifetime, not a crash.
        info = self.client.store_tokens(
            "id", {"access_token": "a", "refresh_token": "r", "expires_in": "soon"}
        )
        self.assertGreater(info["until"], time.time() + 3000)
        self.client.save.assert_called_once()

    def test_concurrent_refresh_spends_token_once(self):
        # Two worker threads must not exchange the same refresh token twice:
        # rotation would invalidate the copy the other thread just stored.
        state = {"info": {"client": "cid", "access": "old", "refresh": "r", "until": 0}}
        client = connection.Client("https://example.org")
        client.load = Mock(side_effect=lambda: dict(state["info"]))
        client.save = Mock(side_effect=lambda info: state.update(info=dict(info)))

        def request(path, fields=None, token=None, as_json=False):
            if path == "/api/oauth/token":
                time.sleep(0.2)
                state["info"] = {
                    "client": "cid",
                    "access": "new",
                    "refresh": "r2",
                    "until": time.time() + 3600,
                }
                return {
                    "access_token": "new",
                    "refresh_token": "r2",
                    "scope": "glucose.read",
                }
            return [row()]

        client.request = Mock(side_effect=request)
        results, errors = [], []

        def poll():
            try:
                results.append(client.read_entries(1))
            except Exception as e:  # noqa: BLE001 - reported to the assertion
                errors.append(e)

        threads = [threading.Thread(target=poll) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)
        self.assertEqual(errors, [])
        self.assertEqual(results, [[row()], [row()]])
        token_calls = [
            call
            for call in client.request.call_args_list
            if call.args[0] == "/api/oauth/token"
        ]
        self.assertEqual(len(token_calls), 1)

    def test_scope_edge_cases(self):
        # An explicit empty, non-string or extra scope is not a silent pass.
        for scope in ("", 123, "glucose.read extra"):
            self.assertRaises(
                connection.AuthError,
                self.client.store_tokens,
                "id",
                {"scope": scope, "access_token": "a", "refresh_token": "r"},
            )
        self.client.save.assert_not_called()
        # A missing scope keeps the OAuth default: the scope we requested.
        info = self.client.store_tokens(
            "id", {"access_token": "a", "refresh_token": "r"}
        )
        self.assertEqual(info["access"], "a")


SERVER_STATE = {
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


class Harness:
    """A minimal stand-in exercising Widget sync logic without GTK."""

    def __init__(self):
        self.client = object()
        self.pref = {}
        self.syncing = True
        self.sync_ok = 0
        self.sync_issue = ""
        self.live = False
        self.data = []
        self.issue = ""
        self.next_sync = 0
        self.draws = 0
        self.saved = 0

    def paint(self):
        self.draws += 1

    def save(self):
        self.saved += 1

    received = None
    band_received = None
    sync_line = None


for name in ("band_received", "sync_line"):
    setattr(Harness, name, getattr(__import__("widget").Widget, name))


class ThresholdSync(unittest.TestCase):
    def setUp(self):
        self.h = Harness()

    def test_success_cached(self):
        self.h.band_received(self.h.client, SERVER_STATE, "")
        self.assertFalse(self.h.syncing)
        self.assertEqual(
            self.h.pref["thresholds"],
            {
                "veryLow": 54,
                "low": 70,
                "high": 180,
                "veryHigh": 250,
                "targetLow": None,
                "targetHigh": None,
            },
        )
        self.assertTrue(self.h.sync_ok)
        self.assertEqual(self.h.sync_issue, "")
        self.assertGreater(self.h.next_sync, 0)
        self.assertEqual(self.h.draws, 1)

    def test_wrong_server_ignored(self):
        self.h.band_received(object(), SERVER_STATE, "")
        self.assertEqual(self.h.pref, {})

    def test_malformed_keeps_last_valid(self):
        self.h.band_received(self.h.client, SERVER_STATE, "")
        first = self.h.pref["thresholds"]
        for bad in ({}, {"thresholds": "junk"}, None, {"thresholds": {"low": 1}}):
            self.h.band_received(self.h.client, bad, "")
            self.assertEqual(self.h.pref["thresholds"], first)
        self.assertEqual(self.h.sync_issue, "invalid")
        # A later good load clears the failure marker.
        self.h.band_received(self.h.client, SERVER_STATE, "")
        self.assertEqual(self.h.sync_issue, "")

    def test_http_issues(self):
        for code in (403, 429, 500):
            self.h.band_received(self.h.client, None, "HTTP %d" % code)
            self.assertNotIn("thresholds", self.h.pref)
            self.assertEqual(self.h.sync_issue, "HTTP %d" % code)

    def test_auth_not_shown_as_sync_error(self):
        self.h.band_received(self.h.client, None, "auth")
        self.assertEqual(self.h.sync_issue, "")
        self.assertFalse(self.h.syncing)

    def test_sync_line_sources(self):
        self.h.sync_ok = NOW
        self.assertEqual(
            self.h.sync_line(),
            (
                "Границы: 3,9–10,0 ммоль/л · Границы Nocturne · Обновлено "
                if RU
                else "Thresholds: 3.9–10.0 mmol/L · Nocturne thresholds · Synced "
            )
            + card.clock(NOW),
        )
        self.h.pref["threshold_source"] = "custom"
        self.h.pref["low"], self.h.pref["high"] = 60, 220
        self.assertIn("Свои границы" if RU else "Custom thresholds", self.h.sync_line())
        self.assertIn("3,3" if RU else "3.3", self.h.sync_line())
        self.h.sync_issue = "HTTP 500"
        self.assertIn("Используются сохранённые границы" if RU else "Using saved thresholds", self.h.sync_line())
        self.h.pref["mgdl"] = True
        self.assertIn("мг/дл" if RU else "mg/dL", self.h.sync_line())
        self.assertIn("60–220", self.h.sync_line())

    def test_sync_time_persisted_without_changes(self):
        # The settings line shows the sync time after a restart, so a
        # successful sync must hit the disk even when values are unchanged.
        self.h.band_received(self.h.client, SERVER_STATE, "")
        self.h.band_received(self.h.client, SERVER_STATE, "")
        self.assertEqual(self.h.saved, 2)


class HostileInput(unittest.TestCase):
    def test_huge_thresholds_do_not_crash(self):
        huge = 10**400
        self.assertIsNone(bands.number(huge))
        self.assertIsNone(bands.number(float("inf")))
        self.assertIsNone(
            bands.parse(
                {"thresholds": {"veryLow": huge, "low": 70, "high": 180, "veryHigh": 250}}
            )
        )
        # The same value cached in preferences must not break the menu line.
        applied = bands.effective(
            {
                "thresholds": {
                    "veryLow": huge,
                    "low": 70,
                    "high": 180,
                    "veryHigh": 250,
                    "targetLow": None,
                    "targetHigh": None,
                }
            }
        )
        self.assertEqual(applied["source"], "nocturne")

    def test_span_rejects_bool_and_float_hours(self):
        for hours in (True, 2.0, 4, "six", None):
            self.assertEqual(card.span({"hours": hours}), card.WINDOW, repr(hours))
        self.assertEqual(card.span({"hours": 2}), 7200)

    def test_svg_strips_control_characters(self):
        from panel import render

        out = card.text(0, 0, "a\x00b\x01c")
        self.assertNotIn("\x00", out)
        self.assertNotIn("\x01", out)
        self.assertIn("\ufffd", out)
        card.text(0, 0, 123)  # non-strings must not crash painting either
        render(
            '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20">'
            + out
            + "</svg>",
            1,
        )


class HostileConfig(unittest.TestCase):
    def read(self, text):
        import tempfile
        import settings

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(text)
            with patch.object(settings, "PREF", path):
                return settings.read_config()

    def test_wrong_types_are_dropped(self):
        import json

        pref = self.read(
            json.dumps(
                {
                    "site": "https://example.org",
                    "x": "abc",
                    "y": None,
                    "label": 123,
                    "hours": 4,
                    "mgdl": "yes",
                    "visible": "yes",
                    "language": "xx",
                    "threshold_source": 42,
                    "low": -5,
                    "high": "180",
                    "thresholds_time": "yesterday",
                    "thresholds": {"low": "x"},
                }
            )
        )
        self.assertEqual(pref["site"], "https://example.org")
        for key in (
            "x",
            "y",
            "label",
            "hours",
            "mgdl",
            "visible",
            "language",
            "threshold_source",
            "low",
            "high",
            "thresholds_time",
            "thresholds",
        ):
            self.assertNotIn(key, pref)

    def test_deeply_nested_config_is_empty(self):
        self.assertEqual(self.read("[" * 10000 + "]" * 10000), {})

    def test_huge_numbers_are_dropped(self):
        import json

        self.assertEqual(
            self.read(json.dumps({"x": 10**400, "thresholds_time": 10**400})), {}
        )

    def test_valid_config_round_trips(self):
        import json

        pref = self.read(
            json.dumps(
                {
                    "site": "https://example.org:8443",
                    "label": "Home",
                    "x": 10.5,
                    "y": 20,
                    "hours": 6,
                    "mgdl": True,
                    "visible": False,
                    "pinned": True,
                    "language": "ru",
                    "threshold_source": "custom",
                    "low": 60,
                    "high": 220,
                    "thresholds": {"low": 70, "high": 180, "targetLow": None},
                    "thresholds_time": 1700000000,
                }
            )
        )
        self.assertEqual(pref["site"], "https://example.org:8443")
        self.assertEqual(pref["hours"], 6)
        self.assertEqual(pref["language"], "ru")
        self.assertEqual(pref["thresholds_time"], 1700000000)
        self.assertEqual(len(pref), 14)

    def test_thresholds_with_null_target_survive(self):
        # The sync writes targetLow/targetHigh as null without a personal
        # target; dropping the cache here would lose the offline fallback.
        import json

        pref = self.read(
            json.dumps(
                {
                    "thresholds": {
                        "veryLow": 54,
                        "low": 70,
                        "high": 180,
                        "veryHigh": 250,
                        "targetLow": None,
                        "targetHigh": None,
                    },
                    "thresholds_time": 1700000000,
                }
            )
        )
        self.assertIn("thresholds", pref)
        self.assertIsNone(pref["thresholds"]["targetLow"])


class ServerSwitch(unittest.TestCase):
    """configure() must not let the previous server block or colour the new one."""

    def make(self, pref):
        import widget as widget_mod

        w = widget_mod.Widget.__new__(widget_mod.Widget)
        w.pref = dict(pref)
        w.win = Mock()
        w.signing = False
        w.configuring = False
        w.cancel = threading.Event()
        w.static_items = []
        w.client = connection.Client(pref["site"]) if pref.get("site") else None
        w.data = []
        w.last_full = 1
        w.next_refresh = 1
        w.next_sync = 1
        w.busy = True
        w.syncing = True
        w.sync_ok = 1234
        w.sync_issue = "HTTP 500"
        w.needs_login = False
        w.issue = "Connecting…"
        w.last_draw = None
        w.start_login_if_needed = False
        w.apply_pin = Mock()
        w.visible = Mock()
        w.tick = Mock()
        w.paint = Mock()
        return w

    def test_autostart_recovers_when_keyring_appears(self):
        import widget

        w = self.make({"site": "https://example.org"})
        w.sign_in = Mock()
        w.client.request = Mock(return_value=[row()])
        saved = {"client": "cid", "access": "saved", "refresh": "r", "until": 9e12}
        w.client.load = Mock(side_effect=[{}, saved])
        with patch.object(widget.threading, "Thread", side_effect=lambda target, **kw: Mock(start=target)), \
                patch.object(widget.GLib, "idle_add", side_effect=lambda fn, *args: fn(*args)), \
                patch.object(widget.time, "time", return_value=NOW) as clock:
            w.busy = False
            w.refresh()
            self.assertTrue(w.needs_login)
            self.assertEqual(w.next_refresh, NOW + 30)
            w.client.request.assert_not_called()
            clock.return_value = NOW + 31
            w.last_tick = NOW + 30
            w.next_sync = NOW + 120
            widget.Widget.tick(w)
            self.assertFalse(w.needs_login)
            self.assertEqual(w.data[-1].mg, 108)
            self.assertEqual(w.next_sync, 0)
            w.sign_in.assert_not_called()
            w.client.request.assert_called_once()
            self.assertEqual(w.client.request.call_args.kwargs["token"], "saved")

    def test_rejected_credentials_stop_automatic_requests(self):
        w = self.make({"site": "https://example.org"})
        w.received(w.client, [], False, "Sign in again", True)
        self.assertTrue(w.needs_login)
        self.assertEqual(w.next_refresh, float("inf"))

    def test_switch_clears_old_server_state(self):
        import widget as widget_mod

        old = connection.Client("https://a.example.org")
        w = self.make(
            {
                "site": "https://a.example.org",
                "thresholds": {"low": 75, "high": 190},
                "thresholds_time": 123,
                "hours": 2,
            }
        )
        w.client = old
        result = (
            "https://b.example.org",
            "",
            False,
            False,
            "system",
            "nocturne",
            70,
            180,
            2,
        )
        with patch.object(widget_mod, "configure", return_value=result):
            w.configure()
        self.assertFalse(w.syncing)
        self.assertNotIn("thresholds", w.pref)
        self.assertNotIn("thresholds_time", w.pref)
        self.assertEqual(w.sync_ok, 0)
        self.assertEqual(w.sync_issue, "")
        self.assertIsNot(w.client, old)
        self.assertEqual(w.client.site, "https://b.example.org")
        self.assertEqual(w.next_sync, 0)
        self.assertFalse(w.busy)

    def test_hours_change_forces_full_refresh(self):
        import widget as widget_mod

        w = self.make(
            {
                "site": "https://a.example.org",
                "hours": 2,
                "thresholds": {"low": 70, "high": 180},
                "thresholds_time": 123,
            }
        )
        result = (
            "https://a.example.org",
            "",
            False,
            False,
            "system",
            "nocturne",
            70,
            180,
            6,
        )
        with patch.object(widget_mod, "configure", return_value=result):
            w.configure()
        self.assertEqual(w.last_full, 0)
        self.assertEqual(w.next_refresh, 0)
        self.assertEqual(w.pref["hours"], 6)
        # Same server: thresholds and an in-flight sync stay untouched.
        self.assertIn("thresholds", w.pref)
        self.assertTrue(w.syncing)
        self.assertEqual(w.sync_ok, 1234)


class Language(unittest.TestCase):
    def tearDown(self):
        import i18n

        i18n.set_language("system")

    def test_switch(self):
        import i18n

        for choice, value in (("en", "In range"), ("ru", "В диапазоне")):
            i18n.set_language(choice)
            self.assertEqual(i18n.tr("In range"), value)
        i18n.set_language("system")

    def test_unknown_falls_back_to_english(self):
        import i18n

        i18n.set_language("fr")
        self.assertFalse(i18n.RU)
        self.assertEqual(i18n.tr("Quit"), "Quit")

    def test_status_roundtrip(self):
        import i18n

        # Existing strings are re-rendered in the language now selected.
        i18n.set_language("en")
        self.assertEqual(i18n.translate_status("Соединение…"), "Connecting…")
        self.assertEqual(i18n.translate_status("Connecting…"), "Connecting…")
        i18n.set_language("ru")
        self.assertEqual(i18n.translate_status("Connecting…"), "Соединение…")
        self.assertEqual(
            i18n.translate_status("Код входа  ABC-123"), "Код входа  ABC-123"
        )
        self.assertEqual(
            i18n.translate_status("Device code  ABC-123"), "Код входа  ABC-123"
        )


class SettingsUpgrade(unittest.TestCase):
    def test_v010_settings_still_load(self):
        import json
        import tempfile
        import settings

        old = {
            "site": "https://example.org",
            "label": "Home",
            "mgdl": True,
            "visible": False,
            "x": 12,
            "y": 34,
            "pinned": True,
            "low": 70,
            "high": 180,
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text(json.dumps(old))
            with patch.object(settings, "PREF", path):
                read = settings.read_config()
        self.assertEqual(read["site"], "https://example.org")
        self.assertTrue(read["mgdl"])
        # New options fall back to defaults instead of breaking startup.
        self.assertEqual(read.get("language", "system"), "system")
        self.assertEqual(read.get("hours"), None)
        self.assertEqual(read.get("threshold_source"), None)
        self.assertEqual(bands.custom(read), (70, 180))
        self.assertEqual(bands.effective(read)["source"], "nocturne")

    def test_broken_config_is_empty(self):
        import tempfile
        import settings

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings.json"
            path.write_text("{not json")
            with patch.object(settings, "PREF", path):
                self.assertEqual(settings.read_config(), {})
