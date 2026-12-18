# Nocturne Glucose for Ubuntu

[Download the Ubuntu package](https://github.com/feskov801/nocturne-ubuntu-widget/releases/latest/download/nocturne-ubuntu-widget.deb) · [Инструкция на русском](README.ru.md) · [Releases](https://github.com/feskov801/nocturne-ubuntu-widget/releases)

An independent [Nocturne](https://github.com/nightscout/nocturne) client for Ubuntu. See your latest sensor reading and trend arrow in the GNOME top bar. Pin a chart above your windows or keep just the indicator. Choose a history of 1, 2, 3 or 6 hours.

| Desktop card | Right-click menu |
| :---: | :---: |
| <img src="docs/mmol.png" width="308" alt="Two hours of glucose readings in mmol/L with a steady trend"> | <img src="docs/menu-en.png" width="378" alt="Widget menu showing reading age, refresh, settings and active thresholds"> |

<img src="docs/gnome-top-bar.webp" width="740" alt="GNOME top bar showing a green drop, 4.5 and a steady trend arrow above a browser window">

The card and menu previews use fictional readings. The widget requests only `glucose.read`. **This secondary display provides no alarms, dose calculations or treatment advice.** Keep your primary monitor and alerts active.

## Install

Designed for Ubuntu 24.04 with GNOME, Ubuntu AppIndicators and GNOME Keyring. Tested on X11. Under Wayland, window placement and pinning may be limited. You need an HTTPS [Nocturne](https://github.com/nightscout/nocturne) server that supports OAuth device authorization and dynamic client registration. A standalone Nightscout server is not supported.

Download the [latest .deb](https://github.com/feskov801/nocturne-ubuntu-widget/releases/latest/download/nocturne-ubuntu-widget.deb) and run this command in the download folder.

```sh
sudo apt install ./nocturne-ubuntu-widget.deb
```

Open **Nocturne Glucose** from the app launcher. Updates use the same command with the new package. To check a download, get `SHA256SUMS` from the same release and run `sha256sum -c SHA256SUMS` in that folder.

## Connect

1. Enter your server origin, such as `https://nocturne.example.org`. Leave out paths, credentials and tokens.
2. Choose mmol/L or mg/dL, the chart period and the language. A display name and autostart are optional. Click **Save**.
3. In the browser, check the device code and approve **Nocturne Glucose for Ubuntu** with the single permission `glucose.read`. If your signed-in account is in another browser profile, open `/oauth/device` on your own server there and enter the code shown on the widget.

Click the drop in the top bar or right-click the card to access settings, refresh or quit. Drag the card to move it. Double-click to open your dashboard. The pin keeps it above windows and the minus hides it.

<details>
<summary>View connection, display and threshold settings</summary>

<img src="docs/settings-en.png" width="589" alt="GTK settings with an example server address, units, chart period and threshold source">

</details>

## Glucose colours and thresholds

The widget polls Nocturne directly at `GET /api/v1/entries/sgv.json` about every 30 seconds. Outside the selected range, the top bar also shows **Low**, **Very low**, **High** or **Very high** next to the trend arrow. Click the drop to check the active range. Server notification rules are separate.

<img src="docs/drops.png" width="580" alt="Five glucose bands and the grey unavailable icon">

By default the widget takes its colour thresholds straight from the server: `GET /api/v4/current-therapy-state` is read with the same `glucose.read` permission, roughly every 10 minutes, at startup and after the computer wakes. The thresholds are cached, so a server outage keeps the last known range — the widget says so under **Settings…** and in the menu.

Three sources are available in Settings:

| Source | Behaviour |
| --- | --- |
| **Nocturne thresholds** (default) | The chart band the server computes: low 70 / high 180 mg/dL with the very-low and very-high edges. |
| **Personal target range** | The target of the active therapy profile, when the server reports one. |
| **Custom thresholds** | Manually set bounds, kept on this computer. |

| Colour | Meaning | Panel drop |
| --- | --- | --- |
| Deep red | Very low | Filled drop, double chevron down |
| Red | Below range | Filled drop, chevron down |
| Green | In range | Filled drop, bar |
| Orange | Above range | Filled drop, chevron up |
| Deep orange | Very high | Filled drop, double chevron up |
| Grey | Stale, offline or unknown | Hollow drop, cross |

The colour, the drop's inner shape and the text labels repeat the same information, so it stays readable with impaired colour vision. The last applied thresholds are always shown in the menu.

**Asked to sign in after a restart?** If the keyring has no saved login yet, the widget checks again every 30 seconds. Unlock the Ubuntu login keyring if prompted, then click **Refresh now** to check immediately. **Sign in again** after a rejected token requires a fresh approval.

## Reading the display

<img src="docs/mgdl.png" width="308" alt="The same two-hour chart in mg/dL">

**Seeing a dash instead of a number?** After five minutes the widget hides the old value and shows its timestamp. Choose **Refresh now** and compare that time with the latest reading in Nocturne. If both show the same old timestamp, check whether your uploader is sending new readings to the server.

| Display | Meaning |
| --- | --- |
| Number, arrow, and Δ value | Latest sensor reading, checked every 30 seconds. Δ is the change over the last 5–15 minutes, shown only from two valid readings. |
| Line and point colour | The state of each reading against the thresholds. Stale or failed checks turn grey. |
| Exclamation mark | The last check failed. The last reading remains visible only while fresh. |
| Dash and time | The latest sample is at least five minutes old or has no usable sensor value. The time identifies the sample. |
| Missing line segment | More than five minutes between samples, or an invalid value. |
| Dashed band on the chart | The personal target range, when the server reports one. |

The laptop cannot update while asleep; both the readings and the thresholds refresh as soon as it wakes.

## Privacy and removal

- The app reads glucose data directly from your server. It requests no write permissions for glucose, treatments or settings, never changes server settings, and adds no telemetry. Sign-in goes through the standard OAuth register/device-approval/token endpoints; the browser handles approval. Credentials are stored per server in the desktop keyring.
- Readings are held in memory. Server address, optional display name, layout and display preferences (units, language, chart period) are saved under `~/.config/nocturne-ubuntu-widget/`, together with custom thresholds and the last server thresholds synchronised for colouring. Remember that the panel can be visible in screen shares.
- Before uninstalling, disable autostart, choose **Forget current server on this computer** and quit. Switching servers alone keeps earlier keyring entries. Revoke the connection in Nocturne to end server-side access.
- Run `sudo apt remove nocturne-ubuntu-widget`. Personal settings and keyring items are not removed by apt.

## Development

The package uses system Python and GTK 3. See [runtime dependencies](packaging/control). With those installed, run the following in a graphical session from the repository root.

```sh
PYTHONPATH=app /usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 app/widget.py
./packaging/build.sh
```

The build produces a .deb and SHA256SUMS under `dist/`. The source launcher shares preferences with the package. Autostart requires the installed desktop entry. Continuous integration runs the tests and the build on GitHub Actions; see [.github/workflows/ci.yml](.github/workflows/ci.yml).

Localization lives in `app/i18n.py`: English keys with one catalog per language, so adding a language is a single dictionary.

## Contributing

[Report an issue](https://github.com/feskov801/nocturne-ubuntu-widget/issues/new) · [Changelog](CHANGELOG.md)

Include the widget, Ubuntu and GNOME versions, your session type (X11 or Wayland) and steps to reproduce. Remove personal readings, hostnames, tokens and device codes from screenshots and logs.

For a pull request, run the tests above and use fictional readings for any UI examples. The [chart preview script](docs/preview.py) uses the same renderer as the widget.

## License

The [MIT License](LICENSE) allows anyone to use, modify and distribute the widget for free, including commercially. Keep the copyright and license notices with copies or substantial portions of the software.
