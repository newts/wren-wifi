"""Parser for the text printed by `iw dev <if> scan` and `scan dump`."""

import datetime
import re

from .channels import band_of, to_freq
from .model import Network

_BSS = re.compile(r"^BSS ([0-9a-fA-F:]{17})")
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_ESCAPE = re.compile(r"\\x([0-9a-fA-F]{2})")


def decode_ssid(raw):
    """iw prints odd bytes as \\xNN. Turn UTF-8 back into text, and give
    '' for a hidden network (empty, or only NUL bytes)."""
    data = _ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), raw)
    try:
        # Escaped bytes are now chars < 256; other text must stay as it is.
        data = data.encode("latin-1").decode("utf-8")
    except UnicodeError:
        if "\\x" in raw:
            return raw
        data = raw
    if not data.strip("\0"):
        return ""
    return data if data.isprintable() else raw


def _number(text):
    found = _NUMBER.search(text)
    return float(found.group()) if found else None


def _security(privacy, wpa, rsn):
    if rsn is None and wpa is None:
        return "WEP" if privacy else "Open"
    suites = f"{rsn or ''} {wpa or ''}"
    enterprise = "802.1X" in suites or "SUITE-B" in suites.upper()
    names = []
    if wpa is not None:
        names.append("WPA")
    if rsn is not None:
        sae = "SAE" in rsn
        psk = "PSK" in rsn
        if "OWE" in rsn or "00-0f-ac:18" in rsn:
            return "Enhanced Open"
        if psk or not sae:
            names.append("WPA2")
        if sae:
            names.append("WPA3")
    label = "/".join(names)
    if enterprise:
        return label + " Enterprise"
    if label == "WPA3":
        return "WPA3 SAE"
    if "WPA3" not in names and "PSK" in suites:
        return label + " PSK"
    return label


class _Block:
    """Collects one BSS worth of lines."""

    def __init__(self, bssid, associated, now):
        self.net = Network(bssid=bssid.lower(), associated=associated,
                           first_seen=now, last_seen=now)
        self.now = now
        self.section = ""
        self.privacy = False
        self.auth = {}
        self.ciphers = []
        self.ht_offset = ""
        self.ht_wide = True
        self.vht = {}
        self.he_width = 0
        self.he_centers = {}

    def line(self, text):
        net = self.net
        # Top level fields have exactly one tab; details are deeper.
        if text.startswith("\t") and text[1:2] not in ("\t", " "):
            name, _, value = text[1:].partition(":")
            self.section = name
            if name == "SSID":
                net.ssid = decode_ssid(value[1:])
                return
            value = value.strip()
            if name == "freq":
                net.frequency = int(_number(value) or 0)
            elif name == "signal":
                level = _number(value)
                if level is not None:
                    # Some drivers only report quality out of 100.
                    if "dBm" not in value:
                        level = level / 2 - 100
                    net.signal = net.strongest = round(level)
            elif name == "last seen" and "ms ago" in value:
                ago = datetime.timedelta(milliseconds=_number(value) or 0)
                net.last_seen = net.first_seen = self.now - ago
            elif name == "capability":
                words = value.split()
                self.privacy = "Privacy" in words
                if "IBSS" in words:
                    net.mode = "Ad-Hoc"
            elif name == "DS Parameter set":
                net.channel = int(_number(value) or 0)
            elif name in ("RSN", "WPA"):
                self.auth.setdefault(name, "")
            elif name == "MESH ID":
                net.mode = "Mesh"
                net.ssid = net.ssid or decode_ssid(value)
            return

        name, _, value = text.strip().lstrip("* ").partition(":")
        name, value = name.strip().lower(), value.strip()
        section = self.section.lower()
        if section in ("rsn", "wpa"):
            if name == "authentication suites":
                self.auth[self.section] = value
            elif name == "pairwise ciphers":
                self.ciphers += [c for c in value.split()
                                 if c not in self.ciphers]
        elif section == "bss load":
            if name == "station count":
                net.stations = int(_number(value) or 0)
            elif name == "channel utilisation":
                net.utilization = round((_number(value) or 0) / 255 * 100, 1)
        elif section == "ht operation":
            if name == "primary channel":
                net.channel = int(_number(value) or 0)
            elif name == "secondary channel offset":
                self.ht_offset = value if value in ("above", "below") else ""
            elif name == "sta channel width":
                self.ht_wide = "20 MHz" not in value
        elif section == "vht operation":
            if name in ("channel width", "center freq segment 1",
                        "center freq segment 2"):
                self.vht[name[-1] if "segment" in name else "width"] = \
                    int(_number(value) or 0)
        elif section == "he operation":
            if name == "channel width":
                sizes = [int(n) for n in re.findall(r"\d+", value)]
                self.he_width = max(sizes, default=0)
            elif name.startswith("center frequency segment"):
                self.he_centers[name[-1]] = int(_number(value) or 0)

    def finish(self):
        net = self.net
        net.security = _security(self.privacy, self.auth.get("WPA"),
                                 self.auth.get("RSN"))
        net.cipher = "/".join(self.ciphers) or (
            "WEP" if net.security == "WEP" else "")
        if self.ht_offset and self.ht_wide:
            net.width, net.secondary = 40, self.ht_offset
        mode = self.vht.get("width", 0)
        if band_of(net.frequency) == "5" and mode:
            seg1, seg2 = self.vht.get("1", 0), self.vht.get("2", 0)
            net.width, center = 80, seg1
            if mode == 2:
                net.width = 160
            elif mode == 1 and seg2 and abs(seg2 - seg1) == 8:
                net.width, center = 160, seg2
            if center:
                net.center = to_freq(center)
        if band_of(net.frequency) == "6" and self.he_width in (40, 80, 160):
            net.width = self.he_width
            center = (self.he_centers.get("1") if net.width == 160
                      else 0) or self.he_centers.get("0")
            if center:
                net.center = to_freq(center, "6")
        return net.finish()


def parse(text, now=None):
    """Return a list of Network. Blocks cut short (no frequency) are dropped."""
    now = now or datetime.datetime.now()
    blocks, block = [], None
    for line in text.split("\n"):
        start = _BSS.match(line)
        if start:
            block = _Block(start.group(1), "associated" in line, now)
            blocks.append(block)
        elif block:
            # "RSN:  * Version: 1" shares a line with its first detail; no
            # field we need is ever first, so the header alone is enough.
            block.line(line.rstrip("\r"))
    return [n for n in (b.finish() for b in blocks) if n.frequency]
