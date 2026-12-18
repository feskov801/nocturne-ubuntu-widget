"""Offline regression tests. No production account or keyring access required."""

import io
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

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
