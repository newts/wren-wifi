# Wren WiFi

A small GTK 3 WiFi monitor for Raspberry Pi and general Linux desktops. Its
screens follow [Sparrow-WiFi](https://github.com/ghostop14/sparrow-wifi), but
it only does WiFi: no Bluetooth, GPS, maps, spectrum, remote agent or Falcon.

| Dark | Red |
|---|---|
| ![Main screen, Dark theme](docs/dark.png) | ![Main screen, Red theme](docs/red.png) |
| **Green, following one network** | **Light high contrast** |
| ![Telemetry window, Green theme](docs/green.png) | ![Main screen, Light high contrast theme](docs/light.png) |

Other networks' names are scrambled and blurred here, and all MAC addresses
are made up.

## What it does

- Lists nearby networks: MAC, vendor, SSID, security, channel, signal, width,
  channel use, stations and an RSSI bar. Click a heading to sort.
- Draws channel use for 2.4 and 5 GHz, and 6 GHz once something is heard there.
  Hover for details, click to select, double-click for telemetry.
- Telemetry window for one network: cipher, first and last seen, signal history, tracker rings, a sample
  table, CSV export and streaming save. **Slower** and **Faster** choose up to
  10 scans a second, by listening to that network's channel only.
- **Normal** mode sweeps every channel. **Hunt** mode scans only the channels
  you list (`1, 6, 36-48, 5180`, 6 GHz as `6g5`) for quicker updates.
- Imports and exports CSV and JSON in Sparrow-WiFi's layout, and imports saved
  `iw dev wlan0 scan` output.
- Themes: Dark, Red, Green and Light high contrast. The choice is remembered.

## Requirements

Python 3.9+, GTK 3 with Python bindings, `iw`, and NetworkManager and/or polkit.

    # Raspberry Pi OS, Debian, Ubuntu
    sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 iw pkexec
    # Fedora
    sudo dnf install python3-gobject python3-cairo gtk3 iw polkit
    # Arch
    sudo pacman -S python-gobject python-cairo gtk3 iw polkit

For vendor names, have one of `ieee-data`, `hwdata`, `nmap` or Wireshark installed.

## Run or install

    ./bin/wren-wifi                 # straight from this folder
    sudo ./install.sh               # for everyone, with a menu entry
    ./install.sh --user             # only for you
    sudo ./install.sh --uninstall   # remove (or --user --uninstall)

`wren-wifi --help` lists the options, such as `--scan`, `--theme red` or a
saved scan to open.

## Permissions

The window never needs root. Normal mode asks NetworkManager to scan, which
takes some seconds per sweep. Hunt mode, the faster telemetry
speeds and **Scan > Administrator scanning** start `libexec/wren-wifi-helper` through `pkexec`, which asks for a password.
That helper can only run `iw dev <interface> scan`, and exits with the app.
Without NetworkManager, turn on Administrator scanning.

With `--user`, the helper is a file you own, so any program running as you could
change it before you approve it. The system-wide install does not have that gap.

## Keys

F11 full screen (remembered), Escape close telemetry, F5 start/stop, Ctrl+T telemetry, Ctrl+C copy, Delete remove, Ctrl+L clear,
Ctrl+Q quit.

## Tests

    python3 -m unittest

## License

GPL-3.0, see LICENSE.
