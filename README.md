# Nocturne Glucose for Ubuntu

[Download the Ubuntu package](https://github.com/feskov801/nocturne-ubuntu-widget/releases/latest/download/nocturne-ubuntu-widget.deb) · [Инструкция на русском](README.ru.md) · [Releases](https://github.com/feskov801/nocturne-ubuntu-widget/releases)

See the latest sensor reading and trend arrow in the GNOME top bar. Keep the two-hour graph on your desktop, pin it above your windows, or hide it and use just the indicator.

<p>
  <img src="docs/mmol.png" width="308" alt="Example glucose chart in mmol/L">
  <img src="docs/mgdl.png" width="308" alt="The same synthetic chart in mg/dL">
</p>

Both previews use [fictional readings](docs/preview.py). The indicator uses the direction reported by your server. It leaves out the arrow when the direction is unknown.

## Install

Designed for Ubuntu 24.04 with GNOME, Ubuntu AppIndicators and GNOME Keyring. Tested on X11. Under Wayland, window placement and pinning may be limited. You need an HTTPS [Nocturne](https://github.com/nightscout/nocturne) server that supports OAuth device authorization and dynamic client registration. A standalone Nightscout server is not supported.

Download the [latest .deb](https://github.com/feskov801/nocturne-ubuntu-widget/releases/latest/download/nocturne-ubuntu-widget.deb) and run this command in the download folder.

```sh
sudo apt install ./nocturne-ubuntu-widget.deb
```

Open **Nocturne Glucose** from the app launcher. Updates use the same command with the new package. To check a download, get `SHA256SUMS` from the same release and run `sha256sum -c SHA256SUMS` in that folder.

## Connect

1. Enter your server origin, such as `https://nocturne.example.org`. Leave out paths, credentials and tokens.
2. Choose mmol/L or mg/dL. A display name and autostart are optional. Click **Save**.
3. In the browser, check the device code and approve **Nocturne Glucose for Ubuntu** with the single permission `glucose.read`. If your signed-in account is in another browser profile, open `/oauth/device` on your own server there and enter the code shown on the widget.

The app follows the desktop language (English or Russian). Click the drop in the top bar or right-click the card to access settings, refresh or quit. Drag the card to move it. Double-click to open your dashboard. The pin keeps it above windows and the minus hides it.

## Reading the display

| Display | Meaning |
| --- | --- |
| Number and optional arrow | Latest sensor reading, checked every 30 seconds. The chart spans two hours. |
| Exclamation mark | The last check failed. The last reading remains visible only while fresh. |
| Dash and time | The latest sample is at least five minutes old or has no usable sensor value. The time identifies the sample. |
| Missing line segment | More than five minutes between samples, or an invalid value. |

The line color indicates data availability. It does not classify glucose levels. This is a secondary display with no alarms, dose calculation or treatment advice. Keep your primary monitoring and alert system active. The laptop cannot update while asleep.

## Privacy and removal

- The app reads SGV data directly from your server. It requests no write permissions. There is no analytics service. The browser handles sign-in. Credentials are stored per server in the desktop keyring.
- Readings are held in memory. Server address, optional display name and layout are saved under `~/.config/nocturne-ubuntu-widget/`. Remember that the panel can be visible in screen shares.
- Before uninstalling, disable autostart, choose **Forget current server on this computer** and quit. Switching servers alone keeps earlier keyring entries. Revoke the connection in Nocturne to end server-side access.
- Run `sudo apt remove nocturne-ubuntu-widget`. Personal settings and keyring items are not removed by apt.

## Development

The package uses system Python and GTK 3. See [runtime dependencies](packaging/control). With those installed, run the following in a graphical session from the repository root.

```sh
PYTHONPATH=app /usr/bin/python3 -m unittest discover -s tests -v
/usr/bin/python3 app/widget.py
./packaging/build.sh
```

The build produces a .deb and SHA256SUMS under `dist/`. The source launcher shares preferences with the package. Autostart requires the installed desktop entry.

This is an independent community client. When reporting an issue, include Ubuntu and GNOME versions, X11 or Wayland, and steps to reproduce. Remove personal readings, hostnames, tokens and device codes.
