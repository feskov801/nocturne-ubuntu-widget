# Changelog

## Unreleased

- Recheck saved access before browser approval. Distinguish explicit OAuth failures from temporary HTTP errors and log only diagnostic categories under `widget-auth:`.

- Retry an empty keyring lookup every 30 seconds after desktop login. Keep explicit server rejections separate.

- Show a localized range label beside the trend arrow outside the selected band. Use solid drops with double chevrons for very low and very high readings.

## 0.2.0 — 2026-12-18

### Thresholds

- Glucose colour thresholds now come from the Nocturne server: `GET /api/v4/current-therapy-state`, read with the existing `glucose.read` permission. The legacy `/api/v1/status.json` targets are not used.
- Three sources in Settings: **Nocturne thresholds** (default), **Personal target range** (the active profile's target when the server reports it), and **Custom thresholds**.
- Thresholds sync at startup, after waking from sleep, when the connection returns, and every 10 minutes. The last valid values are cached and survive server outages; the menu and Settings show what is applied and when it last synced.
- Threshold sync never blocks glucose readings.

### Colours

- Five-band classification matching the Nocturne chart: very low, low, in range, high, very high — plus grey for stale, offline or unknown.
- The colour reaches the panel drop, the status dot, the trend arrow, the last chart point and the individual chart line segments.
- New panel icons for very low and very high; every state also has a distinct inner shape, so colour is not the only signal.

### Interface

- Chart period of 1, 2, 3 or 6 hours.
- Δ change over the last 5–15 minutes, only from two valid readings.
- A dashed band marks the personal target range on the chart when the server reports one.
- Language setting: follow Ubuntu (default), English, or Russian. Changes apply without a restart. Russian strings re-render live.
- The applied thresholds and their source are always visible in the menu and Settings.

### Internals

- New `bands` module owns threshold parsing, validation and classification.
- Authorized requests are shared between the readings and the thresholds endpoints; OAuth refresh behaviour is unchanged.
- Credentials created by earlier development builds migrate to the published keyring schema on first lookup.
- Adversarial hardening pass: every settings field is type- and range-checked on load, token refresh is single-flight so two workers can never spend the same refresh token, `forget()` also clears the legacy keyring schema, worker threads always complete even on `KeyboardInterrupt`/`SystemExit`, and switching servers mid-sync no longer wedges threshold sync or leaks the old server's thresholds.
- One widget per server: a second instance against the same origin exits instead of racing the refresh lock.
- `.deb` builds are reproducible (byte-identical for the same commit, verified locally and against CI); CI actions are pinned to commit SHAs and the release job publishes the build job's checksum-verified artifact.
- 67 offline unit tests plus an Xvfb integration run; GitHub Actions workflow for tests and package build.

## 0.1.0 — 2026-12-17

- Floating desktop widget with a two-hour graph, panel indicator with trend arrow.
- OAuth device authorization, automatic token refresh, GNOME Keyring storage, read-only `glucose.read`.
- 30-second updates, stale readings hidden after five minutes, mmol/L and mg/dL, EN/RU, .deb packaging.
