"""Nocturne OAuth device flow. Tokens stay in the user's login keyring."""

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import gi

gi.require_version("Secret", "1")

from gi.repository import GLib, Secret
from i18n import tr

APP = "Nocturne Glucose for Ubuntu"
SCOPE = "glucose.read"
SCHEMA = Secret.Schema.new(
    "io.github.feskov801.NocturneGlucose",
    Secret.SchemaFlags.NONE,
    {"origin": Secret.SchemaAttributeType.STRING},
)
# The first development build used this schema name; its credentials move
# over on the first lookup, so an upgrade keeps the working sign-in.
LEGACY = Secret.Schema.new(
    "local.glucose.UbuntuWidget",
    Secret.SchemaFlags.NONE,
    {"origin": Secret.SchemaAttributeType.STRING},
)


def normalize(raw):
    """Only allow HTTPS origins. Never accept token URLs or silently change hosts."""
    raw = raw.strip()
    if any(ord(x) < 33 or ord(x) > 126 or x in "?#@%\\ " for x in raw):
        raise ValueError("Invalid origin")
    u = urllib.parse.urlsplit(raw)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.path not in ("", "/")
        or not re.fullmatch(r"[a-zA-Z0-9.:-]+", u.hostname)
        or u.port == 0
        or u.netloc.endswith(":")
    ):
        raise ValueError("Invalid origin")
    host = "[" + u.hostname + "]" if ":" in u.hostname else u.hostname
    return "https://" + host + (f":{u.port}" if u.port and u.port != 443 else "")


class AuthError(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self, site):
        self.site = normalize(site)
        self.attr = {"origin": self.site}
        self.lock = threading.Lock()
        self.forgotten = False

    def forget(self):
        with self.lock:
            Secret.password_clear_sync(SCHEMA, self.attr, None)
            self.forgotten = True

    def request(self, path, fields=None, token=None, as_json=False):
        headers = {
            "Accept": "application/json",
            "Cache-Control": "no-cache",
            "User-Agent": "NocturneUbuntuWidget/0.2.0",
        }
        data = None
        if fields is not None:
            if as_json:
                headers["Content-Type"] = "application/json"
                data = json.dumps(fields).encode()
            else:
                data = urllib.parse.urlencode(fields).encode()
        if token:
            headers["Authorization"] = "Bearer " + token
        req = urllib.request.Request(self.site + path, data=data, headers=headers)
        with urllib.request.build_opener(NoRedirect).open(req, timeout=9) as resp:
            data = resp.read(1024 * 1024 + 1)
            if len(data) > 1024 * 1024:
                raise ValueError("Response too large")
            return json.loads(data)

    def load(self):
        data = Secret.password_lookup_sync(SCHEMA, self.attr, None)
        if not data:
            try:
                legacy = Secret.password_lookup_sync(LEGACY, self.attr, None)
                info = json.loads(legacy) if legacy else None
                if isinstance(info, dict) and info.get("client"):
                    self.save(info)
                    data = json.dumps(info)
            except (GLib.Error, ValueError, TypeError, AuthError):
                pass
        return json.loads(data or "{}")

    def save(self, info):
        # A concurrent token refresh must not restore a forgotten server.
        with self.lock:
            if self.forgotten:
                raise AuthError(tr("Sign in again"))
            if not Secret.password_store_sync(
                SCHEMA,
                self.attr,
                Secret.COLLECTION_DEFAULT,
                APP,
                json.dumps(info),
                None,
            ):
                raise AuthError(tr("Could not save credentials"))

    def store_tokens(self, cid, res, old_refresh=None):
        if res.get("scope") and set(res["scope"].split()) != {SCOPE}:
            raise AuthError(tr("Check permissions"))
        info = {
            "client": cid,
            "access": res["access_token"],
            "refresh": res.get("refresh_token") or old_refresh,
            "until": time.time() + int(res.get("expires_in", 3600)),
        }
        self.save(info)
        return info

    def authorized(self, send):
        """A GET with a live access token, refreshed once when stale.

        `send` performs the request with the token. Any path works with the
        same glucose.read scope; no extra permission is ever requested.
        """
        info = self.load()
        if not info.get("access"):
            raise AuthError(tr("Sign in to Nocturne"))
        for attempt in range(2):
            if attempt or info["until"] < time.time() + 90:
                if not info.get("refresh"):
                    raise AuthError(tr("Sign in again"))
                try:
                    res = self.request(
                        "/api/oauth/token",
                        {
                            "grant_type": "refresh_token",
                            "client_id": info["client"],
                            "refresh_token": info["refresh"],
                        },
                    )
                except urllib.error.HTTPError as e:
                    if e.code in (400, 401, 403):
                        raise AuthError(tr("Sign in again")) from None
                    raise
                info = self.store_tokens(info["client"], res, info["refresh"])
            try:
                return send(info["access"])
            except urllib.error.HTTPError as e:
                if e.code not in (401, 403):
                    raise
        raise AuthError(tr("Check glucose access"))

    def read_entries(self, count):
        return self.authorized(
            lambda token: self.request(
                "/api/v1/entries/sgv.json?count=" + str(count), token=token
            )
        )

    def read_state(self):
        """Current therapy state: the glucose thresholds in force now."""
        return self.authorized(
            lambda token: self.request("/api/v4/current-therapy-state", token=token)
        )

    def login(self, show, cancel):
        cid = self.load().get("client")
        if not cid:
            reg = self.request(
                "/api/oauth/register",
                {
                    "software_id": "io.github.feskov801.NocturneGlucose",
                    "client_name": APP,
                    "redirect_uris": ["http://127.0.0.1/callback"],
                    "scope": SCOPE,
                },
                as_json=True,
            )
            cid = reg["client_id"]
            self.save({"client": cid})
        device = self.request("/api/oauth/device", {"client_id": cid, "scope": SCOPE})
        code = device["user_code"]
        if not re.fullmatch(r"[A-Za-z0-9-]{4,16}", code):
            raise AuthError(tr("Invalid data"))
        url = self.site + "/oauth/device?" + urllib.parse.urlencode({"user_code": code})
        show(url, code, int(device["expires_in"]))
        end = time.time() + int(device["expires_in"])
        interval = max(5, int(device.get("interval", 5)))
        while time.time() < end:
            if cancel.wait(interval) or time.time() >= end:
                break
            try:
                res = self.request(
                    "/api/oauth/token",
                    {
                        "client_id": cid,
                        "device_code": device["device_code"],
                        "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                    },
                )
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    interval += 5
                    continue
                if e.code >= 500:
                    continue
                reason = json.loads(e.read(4096)).get("error")
                if reason == "slow_down":
                    interval += 5
                elif reason != "authorization_pending":
                    raise AuthError(tr("Sign-in declined")) from None
                continue
            except (urllib.error.URLError, TimeoutError):
                continue
            if cancel.is_set():
                return
            self.store_tokens(cid, res)
            return
        raise AuthError(tr("Code expired. Sign in again"))
