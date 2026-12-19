"""Nocturne OAuth device flow. Tokens stay in the user's login keyring."""

import json
import logging
import math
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


def sanitize(info):
    """Keep only credential fields that can actually drive the auth flow.

    A record missing the expiry (or with values of the wrong type) would
    otherwise raise inside `authorized()` forever, so partial token data is
    dropped and only the client id survives — that leads back to sign-in
    instead of a permanent "Invalid data" state.
    """
    if not isinstance(info, dict):
        return {}
    out = {}
    cid = info.get("client")
    if isinstance(cid, str) and cid:
        out["client"] = cid
    access, refresh, until = info.get("access"), info.get("refresh"), info.get("until")
    if (
        isinstance(access, str)
        and access
        and isinstance(refresh, str)
        and refresh
        and isinstance(until, (int, float))
        and not isinstance(until, bool)
        and math.isfinite(until)
    ):
        out.update(access=access, refresh=refresh, until=float(until))
    return out


class AuthError(Exception):
    pass


class MissingCredentials(AuthError):
    """The keyring has no usable record yet. No server rejection occurred."""


class GrantRejected(AuthError):
    """The authorization server explicitly refused the saved grant."""


def refresh_failure(error):
    # Never log a server-supplied string, URL, token or response body.
    try:
        body = json.loads(error.read(4096))
    except (ValueError, TypeError):
        body = None
    code = body.get("error") if isinstance(body, dict) else None
    if code == "invalid_grant":
        reason = {
            "Refresh token has expired.": "expired",
            "Refresh token has been revoked.": "revoked",
            "Authorization grant has been revoked.": "grant_revoked",
            "Client ID does not match.": "client_mismatch",
        }.get(str(body.get("error_description")), "invalid")
        logging.warning("widget-auth: refresh rejected (%s)", reason)
        raise GrantRejected(tr("Sign in again")) from None
    if code in ("invalid_client", "unauthorized_client", "access_denied", "invalid_scope"):
        logging.warning("widget-auth: OAuth client or scope denied")
        raise GrantRejected(tr("Check permissions")) from None
    logging.warning("widget-auth: token endpoint HTTP %d without definitive rejection", error.code)
    raise error


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self, site):
        self.site = normalize(site)
        self.attr = {"origin": self.site}
        # Re-entrant: the credential read/refresh/write transaction nests
        # load() and save() while holding it, so two worker threads can never
        # spend the same refresh token or overwrite fresher credentials.
        self.lock = threading.RLock()
        self.forgotten = False

    def forget(self):
        with self.lock:
            # Legacy first: if that clear fails, the published entry still
            # holds the credentials and nothing is lost. Both schemas go, so
            # a later start cannot resurrect the server from the old record.
            Secret.password_clear_sync(LEGACY, self.attr, None)
            Secret.password_clear_sync(SCHEMA, self.attr, None)
            self.forgotten = True

    def request(self, path, fields=None, token=None, as_json=False):
        headers = {
            "Accept": "application/json",
            "Cache-Control": "no-cache",
            "User-Agent": "NocturneUbuntuWidget/0.2.1~dev3",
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
        with self.lock:
            raw = Secret.password_lookup_sync(SCHEMA, self.attr, None)
            try:
                info = sanitize(json.loads(raw)) if raw else {}
            except (ValueError, TypeError):
                info = {}
            if not info:
                # Nothing usable in the published schema: try the record the
                # first development build left behind, and publish it only if
                # it survives validation.
                try:
                    legacy = Secret.password_lookup_sync(LEGACY, self.attr, None)
                    migrated = sanitize(json.loads(legacy)) if legacy else {}
                except (GLib.Error, ValueError, TypeError):
                    migrated = {}
                if migrated.get("client"):
                    self.save(migrated)
                    info = migrated
                    try:
                        # Migration is one-way: once the published entry holds
                        # the record, the old one must not outlive a Forget.
                        Secret.password_clear_sync(LEGACY, self.attr, None)
                    except GLib.Error:
                        pass
            return info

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
        if not isinstance(res, dict):
            raise AuthError(tr("Invalid data"))
        if "scope" in res:
            # A present scope must be the one requested: an explicit empty
            # or non-string value is not a silent pass.
            scope = res["scope"]
            if not isinstance(scope, str) or set(scope.split()) != {SCOPE}:
                raise AuthError(tr("Check permissions"))
        access = res.get("access_token")
        refresh = res.get("refresh_token") or old_refresh
        if (
            not isinstance(cid, str)
            or not cid
            or not isinstance(access, str)
            or not access
            or not isinstance(refresh, str)
            or not refresh
        ):
            raise AuthError(tr("Invalid data"))
        try:
            until = time.time() + int(res.get("expires_in", 3600))
        except (TypeError, ValueError, OverflowError):
            until = time.time() + 3600
        info = {
            "client": cid,
            "access": access,
            "refresh": refresh,
            "until": until,
        }
        self.save(info)
        return info

    def authorized(self, send):
        """A GET with a live access token, refreshed once when stale.

        `send` performs the request with the token. Any path works with the
        same glucose.read scope; no extra permission is ever requested.
        """
        if self.forgotten:
            raise AuthError(tr("Sign in again"))
        info = self.load()
        if not info.get("access"):
            raise MissingCredentials(tr("Sign in to Nocturne"))
        for attempt in range(2):
            if attempt or info["until"] < time.time() + 90:
                info = self.renew(info, force=bool(attempt))
            try:
                return send(info["access"])
            except urllib.error.HTTPError as e:
                if e.code not in (401, 403):
                    raise
        logging.warning("widget-auth: glucose API denied a refreshed token")
        raise GrantRejected(tr("Check glucose access"))

    def renew(self, info, force=False):
        """Refresh the access token under the credential lock.

        The re-read inside the lock means a second worker thread that arrives
        while the first is refreshing simply reuses the fresh token instead
        of spending the same refresh token twice (rotation would sign the
        user out). `force` is set when the server rejected the token we just
        used: then a token that only another thread refreshed is retried
        first, but the same rejected token is exchanged again.
        """
        with self.lock:
            if self.forgotten:
                raise AuthError(tr("Sign in again"))
            current = self.load()
            fresh = current.get("access") and current.get("until", 0) >= time.time() + 90
            if fresh and (not force or current.get("access") != info.get("access")):
                return current
            if not current.get("client") or not current.get("refresh"):
                raise MissingCredentials(tr("Sign in again"))
            try:
                res = self.request(
                    "/api/oauth/token",
                    {
                        "grant_type": "refresh_token",
                        "client_id": current["client"],
                        "refresh_token": current["refresh"],
                    },
                )
            except urllib.error.HTTPError as e:
                if e.code in (400, 401, 403):
                    refresh_failure(e)
                raise
            return self.store_tokens(current["client"], res, current["refresh"])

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

    def login(self, show, cancel, *, recheck=True):
        # The keyring may have unlocked between the last poll and the click.
        # Probe once before requesting a new device code. Never retry a known
        # rejected grant or turn a network outage into a fresh registration.
        if recheck:
            try:
                self.read_entries(1)
            except (MissingCredentials, GrantRejected):
                pass
            else:
                return
        if cancel.is_set():
            return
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
            if not isinstance(cid, str) or not cid:
                raise AuthError(tr("Invalid data"))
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
