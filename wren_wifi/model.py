"""The network record and the list of everything seen so far."""

import datetime
from collections import deque
from dataclasses import dataclass, field

from .channels import band_of, to_channel

HIDDEN = "<hidden>"


@dataclass
class Network:
    bssid: str
    ssid: str = ""
    mode: str = "AP"
    security: str = "Open"
    cipher: str = ""
    frequency: int = 0
    channel: int = 0
    width: int = 20                 # MHz
    center: int = 0                 # centre of the whole channel, MHz
    secondary: str = ""             # 'above' / 'below' / ''
    signal: int = -100              # dBm
    strongest: int = -100
    utilization: float = -1.0       # percent, -1 when not advertised
    stations: int = -1              # -1 when not advertised
    associated: bool = False
    first_seen: datetime.datetime = field(default_factory=datetime.datetime.now)
    last_seen: datetime.datetime = field(default_factory=datetime.datetime.now)
    vendor: str = ""
    color_index: int = 0

    @property
    def key(self):
        return self.bssid

    @property
    def name(self):
        return self.ssid or HIDDEN

    @property
    def band(self):
        return band_of(self.frequency)

    @property
    def secondary_channel(self):
        if self.width != 40 or self.secondary not in ("above", "below"):
            return 0
        return self.channel + (4 if self.secondary == "above" else -4)

    @property
    def channel_text(self):
        second = self.secondary_channel
        return f"{self.channel}+{second}" if second > 0 else str(self.channel)

    def finish(self):
        """Fill in whatever can be worked out from the other fields."""
        if not self.channel:
            self.channel = to_channel(self.frequency)
        if not self.center:
            self.center = self._guess_center()
        self.strongest = max(self.strongest, self.signal)
        return self

    def _guess_center(self):
        if self.width == 40 and self.secondary:
            return self.frequency + (10 if self.secondary == "above" else -10)
        if self.width > 20 and self.band in ("5", "6"):
            # Wide channels sit on a fixed grid, so the block is known.
            if self.band == "6":
                base = 5945
            else:
                base = 5735 if self.frequency >= 5735 else 5170
            index = (self.frequency - base) // self.width
            return base + index * self.width + self.width // 2
        return self.frequency


class NetworkList:
    """All known networks, merged across scans."""

    HISTORY = 120       # seconds of signal history kept for each network

    def __init__(self):
        self.items = {}
        self.history = {}       # key -> deque of (timestamp, dBm)
        self.newest = 0.0       # time of the latest reading of any network
        self._next_color = 0

    def clear(self):
        self.items.clear()
        self.history.clear()
        self.newest = 0.0
        self._next_color = 0

    def merge(self, networks):
        """Add a scan. Returns the networks that really have a new reading."""
        fresh = []
        for net in networks:
            old = self.items.get(net.key)
            if old is None:
                net.color_index = self._next_color
                self._next_color += 1
            else:
                if net.last_seen <= old.last_seen:
                    continue        # a cached copy of something already shown
                net.color_index = old.color_index
                net.vendor = net.vendor or old.vendor
                net.first_seen = min(old.first_seen, net.first_seen)
                net.strongest = max(old.strongest, net.strongest)
                net.ssid = net.ssid or old.ssid
            self.items[net.key] = net
            self._remember(net)
            fresh.append(net)
        return fresh

    def _remember(self, net):
        when = net.last_seen.timestamp()
        self.newest = max(self.newest, when)
        points = self.history.setdefault(net.key, deque())
        points.append((when, net.signal))
        # Keep one older point, so the line reaches the edge of the graph.
        while len(points) > 1 and points[1][0] < self.newest - self.HISTORY:
            points.popleft()

    def remove(self, key):
        self.history.pop(key, None)
        return self.items.pop(key, None)

    def expired(self, max_age, now=None):
        limit = (now or datetime.datetime.now()) - max_age
        return [k for k, n in self.items.items() if n.last_seen < limit]
