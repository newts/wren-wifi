"""Import and export. CSV and JSON use Sparrow-WiFi's layout, so files move
between the two programs. Wren has no GPS; those columns are written empty."""

import csv
import datetime
import json
import re

from .iwparse import parse as parse_iw
from .model import Network

HEADER = ["macAddr", "vendor", "SSID", "Security", "Privacy", "Channel",
          "Frequency", "Signal Strength", "Strongest Signal Strength",
          "Bandwidth", "Last Seen", "First Seen", "GPS Valid", "Latitude",
          "Longitude", "Altitude", "Speed", "Strongest GPS Valid",
          "Strongest Latitude", "Strongest Longitude", "Strongest Altitude",
          "Strongest Speed", "% Utilization", "# of Stations"]
_NO_GPS = ["False", "0.0", "0.0", "0.0", "0.0"]
_STAMP = "%m/%d/%Y %H:%M:%S"


class FileError(Exception):
    pass


def _when(text):
    try:
        return datetime.datetime.fromisoformat(text).replace(tzinfo=None)
    except ValueError:
        return datetime.datetime.strptime(text, _STAMP)


def _ssid(text):
    # Sparrow writes hidden names as <Unknown> or <Unknown (13)>.
    hidden = re.fullmatch(r"<Unknown( \(\d+\))?>", text)
    return "" if hidden else text


def export_csv(path, networks):
    with open(path, "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(HEADER)
        for n in networks:
            out.writerow([
                n.bssid, n.vendor, n.ssid, n.security, n.cipher,
                n.channel_text, n.frequency, n.signal, n.strongest, n.width,
                n.last_seen.strftime(_STAMP), n.first_seen.strftime(_STAMP),
                *_NO_GPS, *_NO_GPS, n.utilization, n.stations])


def import_csv(path):
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        rows = [r for r in csv.reader(f) if r]
    if not rows or rows[0][0] != "macAddr" or len(rows[0]) < 22:
        raise FileError("This does not look like an exported scan.")
    result = []
    for number, r in enumerate(rows[1:], 2):
        try:
            first, _, second = r[5].partition("+")
            net = Network(
                bssid=r[0].lower(), vendor=r[1], ssid=_ssid(r[2]),
                security=r[3], cipher=r[4], channel=int(first),
                frequency=int(r[6]), signal=int(r[7]), strongest=int(r[8]),
                width=int(r[9]), last_seen=_when(r[10]), first_seen=_when(r[11]))
            if second:
                net.secondary = "above" if int(second) > int(first) else "below"
            if len(r) >= 24:
                net.utilization, net.stations = float(r[22]), int(r[23])
        except (ValueError, IndexError):
            raise FileError(f"Row {number} of the file could not be read.") from None
        result.append(net.finish())
    return result


def export_json(path, networks):
    items = []
    for n in networks:
        item = {
            "type": "wifi-ap", "macAddr": n.bssid, "vendor": n.vendor,
            "ssid": n.ssid, "mode": n.mode, "security": n.security,
            "privacy": n.cipher, "cipher": n.cipher, "frequency": n.frequency,
            "channel": n.channel, "secondaryChannel": n.secondary_channel,
            "secondaryChannelLocation": n.secondary, "thirdChannel": 0,
            "centerFrequency": n.center,
            "signal": n.signal, "stationcount": n.stations,
            "utilization": n.utilization, "strongestsignal": n.strongest,
            "bandwidth": n.width, "firstseen": str(n.first_seen),
            "lastseen": str(n.last_seen)}
        for prefix in ("", "strongest"):
            for name in ("lat", "lon", "alt", "speed"):
                item[prefix + name] = "0.0"
            item[prefix + "gpsvalid"] = "False"
        items.append(item)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"wifi-aps": items}, f, indent=1)


def import_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f)["wifi-aps"]
        return [Network(
            bssid=d["macAddr"].lower(), vendor=d.get("vendor", ""),
            ssid=_ssid(d["ssid"]), mode=d["mode"], security=d["security"],
            cipher=d["privacy"], frequency=int(d["frequency"]),
            channel=int(d["channel"]), width=int(d["bandwidth"]),
            center=int(d.get("centerFrequency", 0)),
            secondary=d.get("secondaryChannelLocation", ""),
            signal=int(d["signal"]), strongest=int(d["strongestsignal"]),
            stations=int(d.get("stationcount", -1)),
            utilization=float(d["utilization"]),
            first_seen=_when(d["firstseen"]), last_seen=_when(d["lastseen"]),
        ).finish() for d in items]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise FileError("This does not look like an exported scan.") from None


def import_iw(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        result = parse_iw(f.read())
    if not result:
        raise FileError("No networks found. Expected saved output of "
                        "'iw dev <interface> scan'.")
    return result


def import_any(path):
    lower = path.lower()
    if lower.endswith(".csv"):
        return import_csv(path)
    if lower.endswith(".json"):
        return import_json(path)
    return import_iw(path)
