"""MAC address -> vendor, from whichever list the system already has."""

import csv
import os
import re

SOURCES = [
    "/usr/share/ieee-data/oui.csv",
    "/var/lib/ieee-data/oui.csv",
    "/usr/share/hwdata/oui.txt",
    "/usr/share/ieee-data/oui.txt",
    "/usr/share/nmap/nmap-mac-prefixes",
    "/usr/share/wireshark/manuf",
]
_NOISE = re.compile(
    r"[,.]?\s*\b(inc|llc|ltd|limited|corp|corporation|co|gmbh|"
    r"technologies|international|electronics|communications)\b\.?.*$", re.I)


def shorten(name):
    return _NOISE.sub("", name).strip(" ,.") or name.strip()


def load(sources=SOURCES):
    """Returns {'AABBCC': 'Vendor'}; empty when no list is installed."""
    for path in sources:
        if not os.path.isfile(path):
            continue
        table = {}
        try:
            with open(path, encoding="utf-8", errors="replace", newline="") as f:
                if path.endswith(".csv"):
                    for row in csv.reader(f):
                        if len(row) > 2 and len(row[1]) == 6:
                            table[row[1].upper()] = row[2]
                else:
                    for line in f:
                        m = re.match(r"\s*([0-9A-Fa-f]{2}[:-]?[0-9A-Fa-f]{2}"
                                     r"[:-]?[0-9A-Fa-f]{2})\s+(?:\(base 16\)\s*)?"
                                     r"([^(\s].*)", line)
                        if m:
                            prefix = re.sub("[:-]", "", m.group(1)).upper()
                            table[prefix] = m.group(2).split("\t")[-1].strip()
        except OSError:
            continue
        if table:
            return table
    return {}


def lookup(table, mac):
    digits = mac.replace(":", "").upper()
    if table.get(digits[:6]):
        return shorten(table[digits[:6]])
    try:
        if int(digits[:2], 16) & 2:
            return "(local)"    # made up by the device, no vendor in it
    except ValueError:
        pass
    return ""
