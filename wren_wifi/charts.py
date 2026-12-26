"""Cairo-drawn charts: channel use, signal history and the tracker."""

import math

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GObject, Gtk, Pango, PangoCairo  # noqa: E402

from .channels import to_freq  # noqa: E402
from .themes import dash, rgb, trace  # noqa: E402

TOP_DBM, BOTTOM_DBM = -10, -100
BANDS = {
    # title, low MHz, high MHz, tick channels, widest tick label
    "2.4": ("2.4 GHz", 2400, 2496, list(range(1, 15))),
    "5": ("5 GHz", 5160, 5900, [36, 44, 52, 60, 100, 108, 116, 124, 132, 140,
                                149, 157, 165, 173]),
    "6": ("6 GHz", 5925, 7125, list(range(1, 234, 16))),
}


class Chart(Gtk.DrawingArea):
    """Common plumbing: theme, text and the dBm grid."""

    def __init__(self, theme):
        super().__init__()
        self.theme = theme
        self.set_has_tooltip(True)
        self.connect("draw", self._on_draw)
        self.connect("query-tooltip", self._on_tooltip)

    def set_theme(self, theme):
        self.theme = theme
        self.queue_draw()

    def _on_draw(self, _widget, cr):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        cr.set_source_rgb(*rgb(self.theme.surface))
        cr.paint()
        self.paint(cr, width, height)

    def _on_tooltip(self, _widget, x, y, _keyboard, tooltip):
        text = self.describe(x, y)
        tooltip.set_text(text or "")
        return bool(text)

    def describe(self, x, y):
        return ""

    def layout(self, text, size=9, bold=False):
        layout = self.create_pango_layout(text)
        font = Pango.FontDescription(f"Sans {'Bold ' if bold else ''}{size}")
        layout.set_font_description(font)
        return layout

    def text(self, cr, text, x, y, color=None, size=9, bold=False,
             align=0.0, valign=0.5):
        layout = self.layout(text, size, bold)
        w, h = layout.get_pixel_size()
        cr.set_source_rgb(*rgb(color or self.theme.muted))
        cr.move_to(x - w * align, y - h * valign)
        PangoCairo.show_layout(cr, layout)
        cr.new_path()       # or the next line would start from this text

    def dbm_grid(self, cr, left, top, right, bottom):
        t = self.theme
        cr.set_line_width(1)
        step = 10 if bottom - top > 200 else 20 if bottom - top > 90 else 30
        for dbm in range(TOP_DBM, BOTTOM_DBM - 1, -step):
            y = round(self.y_of(dbm, top, bottom)) + 0.5
            cr.set_source_rgb(*rgb(t.grid))
            cr.move_to(left, y)
            cr.line_to(right, y)
            cr.stroke()
            self.text(cr, str(dbm), left - 5, y, align=1)
        cr.set_source_rgb(*rgb(t.border))
        cr.move_to(left, bottom + 0.5)
        cr.line_to(right, bottom + 0.5)
        cr.stroke()

    @staticmethod
    def y_of(dbm, top, bottom):
        dbm = max(BOTTOM_DBM, min(TOP_DBM, dbm))
        return top + (TOP_DBM - dbm) / (TOP_DBM - BOTTOM_DBM) * (bottom - top)


class ChannelChart(Chart):
    """Every network of one band as a box: channels used by signal level."""

    LEFT, TOP, RIGHT, BOTTOM = 40, 26, 10, 36

    def __init__(self, theme, band, on_pick):
        super().__init__(theme)
        self.title, self.low, self.high, self.ticks = BANDS[band]
        self.band = band
        self.networks = []
        self.selected = None
        self.on_pick = on_pick
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK)
        self.connect("button-press-event", self._on_click)

    def show(self, networks, selected):  # pylint: disable=arguments-differ
        self.networks = sorted((n for n in networks if n.band == self.band),
                               key=lambda n: n.signal)
        self.selected = selected
        self.queue_draw()

    def _area(self):
        return (self.LEFT, self.TOP,
                self.get_allocated_width() - self.RIGHT,
                self.get_allocated_height() - self.BOTTOM)

    def _box(self, net):
        left, top, right, bottom = self._area()
        scale = (right - left) / (self.high - self.low)
        half = net.width / 2
        x1 = left + (net.center - half - self.low) * scale
        x2 = left + (net.center + half - self.low) * scale
        return (max(left, x1), self.y_of(net.signal, top, bottom),
                min(right, x2), bottom)

    def paint(self, cr, width, height):
        t = self.theme
        left, top, right, bottom = self._area()
        if right - left < 40 or bottom - top < 20:
            return
        self.text(cr, self.title, left, 13, t.text, 11, bold=True)
        self.text(cr, "dBm", 5, 13, size=8)
        count = len(self.networks)
        self.text(cr, f"{count} network{'' if count == 1 else 's'}",
                  right, 13, align=1)
        self.dbm_grid(cr, left, top, right, bottom)

        last = -100
        for channel in self.ticks:
            freq = to_freq(channel, self.band)
            x = left + (freq - self.low) / (self.high - self.low) * (right - left)
            if x - last < 22:
                continue
            last = x
            cr.set_source_rgb(*rgb(t.border))
            cr.move_to(x, bottom)
            cr.line_to(x, bottom + 4)
            cr.stroke()
            self.text(cr, str(channel), x, bottom + 12, align=0.5)
        self.text(cr, "Channel", (left + right) / 2, height - 8, align=0.5, size=8)

        # Weakest first, so strong networks end up on top; selected last.
        order = [n for n in self.networks if n.key != self.selected]
        chosen = [n for n in self.networks if n.key == self.selected]
        for net in order + chosen:
            self._draw_box(cr, net, net.key == self.selected)
        self._labels(cr, left, top, right, chosen + order[::-1])

    def _draw_box(self, cr, net, selected):
        x1, y1, x2, y2 = self._box(net)
        r = min(4, (x2 - x1) / 2, max(0, y2 - y1))
        cr.new_path()
        cr.move_to(x1, y2)
        cr.line_to(x1, y1 + r)
        cr.arc(x1 + r, y1 + r, r, math.pi, 1.5 * math.pi)
        cr.arc(x2 - r, y1 + r, r, 1.5 * math.pi, 2 * math.pi)
        cr.line_to(x2, y2)
        color = rgb(trace(self.theme, net.color_index))
        cr.set_source_rgba(*color, 0.35 if selected else 0.07)
        cr.fill_preserve()
        cr.set_source_rgb(*color)
        cr.set_line_width(4 if selected else 2)
        cr.set_dash(() if selected else
                    dash(net.color_index, len(self.theme.traces)))
        cr.stroke()
        cr.set_dash(())

    def _labels(self, cr, left, top, right, networks):
        """Name the selected and strongest networks where there is room."""
        placed = []
        for net in networks[:12]:
            x1, y1, x2, _ = self._box(net)
            bold = net.key == self.selected
            layout = self.layout(net.name, 8, bold)
            layout.set_ellipsize(Pango.EllipsizeMode.END)
            layout.set_width(130 * Pango.SCALE)
            w, h = layout.get_pixel_extents()[1].width, layout.get_pixel_size()[1]
            x = min(max(left + 2, (x1 + x2 - w) / 2), right - w)
            y = max(top - 2, y1 - h - 2)
            if any(x < px + pw + 4 and px < x + w + 4 and y < py + ph and
                   py < y + h for px, py, pw, ph in placed):
                continue
            placed.append((x, y, w, h))
            offset = layout.get_pixel_extents()[1].x
            # Halo keeps the name readable where lines run behind it.
            cr.move_to(x - offset, y)
            PangoCairo.layout_path(cr, layout)
            cr.set_source_rgb(*rgb(self.theme.surface))
            cr.set_line_width(4)
            cr.set_line_join(cairo.LINE_JOIN_ROUND)
            cr.stroke()
            cr.set_source_rgb(*rgb(self.theme.text))
            cr.move_to(x - offset, y)
            PangoCairo.show_layout(cr, layout)
            cr.new_path()

    def _nearest(self, x, y):
        """The network whose top edge is closest to the pointer."""
        best, best_distance = None, 14
        for net in self.networks:
            x1, y1, x2, y2 = self._box(net)
            if not x1 - 4 <= x <= x2 + 4:
                continue
            distance = abs(y - y1)
            if y1 <= y <= y2:
                distance = min(distance, abs(x - x1), abs(x - x2))
            if distance <= best_distance:
                best, best_distance = net, distance
        return best

    def describe(self, x, y):
        net = self._nearest(x, y)
        return net and (f"{net.name}\n{net.bssid}\n{net.signal} dBm, channel "
                        f"{net.channel_text}, {net.width} MHz wide\n{net.security}")

    def _on_click(self, _widget, event):
        net = self._nearest(event.x, event.y)
        if net:
            self.on_pick(net.key, event.type == Gdk.EventType.DOUBLE_BUTTON_PRESS)
        return True


class SparkCell(Gtk.CellRenderer):
    """A small signal graph for one table row. Time runs to the right edge,
    so the line of a network that is no longer heard drifts to the left."""

    TOP_DBM, BOTTOM_DBM = -30, -95
    MAX_GAP = 45        # seconds without a reading before the line breaks

    key = GObject.Property(type=str, default="")

    def __init__(self, networks, theme):
        super().__init__()
        self.networks = networks
        self.theme = theme

    def do_get_preferred_width(self, _widget):
        return 120, 260

    def do_get_preferred_height(self, _widget):
        return 26, 26

    def do_render(self, cr, _widget, _background, area, flags):
        net = self.networks.items.get(self.key)
        points = self.networks.history.get(self.key)
        if not net or not points:
            return
        t = self.theme
        left, right = area.x + 3, area.x + area.width - 5
        top, bottom = area.y + 3, area.y + area.height - 3
        start = self.networks.newest - self.networks.HISTORY

        def place(when, dbm):
            dbm = max(self.BOTTOM_DBM, min(self.TOP_DBM, dbm))
            share = (self.TOP_DBM - dbm) / (self.TOP_DBM - self.BOTTOM_DBM)
            return (left + (when - start) / self.networks.HISTORY * (right - left),
                    top + share * (bottom - top))

        cr.save()
        cr.rectangle(area.x, area.y, area.width, area.height)
        cr.clip()
        cr.set_line_width(1)
        cr.set_source_rgb(*rgb(t.grid))
        cr.move_to(left, bottom + 0.5)
        cr.line_to(right, bottom + 0.5)
        cr.stroke()
        selected = flags & Gtk.CellRendererState.SELECTED
        cr.set_source_rgb(*rgb(t.on_accent if selected
                               else trace(t, net.color_index)))
        cr.set_line_width(2)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        previous = None
        for when, dbm in points:
            if previous is None or when - previous > self.MAX_GAP:
                cr.move_to(*place(when, dbm))
            else:
                cr.line_to(*place(when, dbm))
            previous = when
        cr.stroke()
        cr.arc(*place(*points[-1]), 2.5, 0, 2 * math.pi)
        cr.fill()
        cr.restore()


class HistoryChart(Chart):
    """Signal of one network over the last samples."""

    SAMPLES = 120
    LEFT, TOP, RIGHT, BOTTOM = 40, 28, 14, 34

    def __init__(self, theme):
        super().__init__(theme)
        self.samples = []       # (datetime, dBm)
        self.color_index = 0

    def add(self, when, dbm):
        self.samples = (self.samples + [(when, dbm)])[-self.SAMPLES:]
        self.queue_draw()

    def _x(self, index):
        right = self.get_allocated_width() - self.RIGHT
        return self.LEFT + index * (right - self.LEFT) / (self.SAMPLES - 1)

    def paint(self, cr, width, height):
        t = self.theme
        right, bottom = width - self.RIGHT, height - self.BOTTOM
        self.text(cr, f"Signal, last {self.SAMPLES} samples", self.LEFT, 14,
                  t.text, 11, bold=True)
        self.text(cr, "dBm", 5, 14, size=8)
        self.dbm_grid(cr, self.LEFT, self.TOP, right, bottom)
        for n in range(0, self.SAMPLES + 1, 20):
            self.text(cr, str(n or 1), self._x(max(0, n - 1)), bottom + 10,
                      align=0.5)
        self.text(cr, "Sample", (self.LEFT + right) / 2, height - 8,
                  align=0.5, size=8)
        if not self.samples:
            self.text(cr, "Waiting for a reading", (self.LEFT + right) / 2,
                      (self.TOP + bottom) / 2, align=0.5, size=11)
            return
        cr.set_source_rgb(*rgb(trace(t, self.color_index)))
        cr.set_line_width(2)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        for i, (_, dbm) in enumerate(self.samples):
            cr.line_to(self._x(i), self.y_of(dbm, self.TOP, bottom))
        cr.stroke()
        cr.arc(self._x(len(self.samples) - 1),
               self.y_of(self.samples[-1][1], self.TOP, bottom), 4, 0, 2 * math.pi)
        cr.fill()

    def describe(self, x, y):
        if not self.samples:
            return ""
        step = self._x(1) - self._x(0)
        index = round((x - self.LEFT) / step) if step else -1
        if 0 <= index < len(self.samples):
            when, dbm = self.samples[index]
            return f"{dbm} dBm at {when:%H:%M:%S.%f}"[:-5]
        return ""


class Tracker(Chart):
    """Rings from 0 dBm (centre) to -100. The disc shrinks as you get closer."""

    def __init__(self, theme):
        super().__init__(theme)
        self.dbm = None
        self.color_index = 0

    def set_level(self, dbm):
        self.dbm = dbm
        self.queue_draw()

    def paint(self, cr, width, height):
        t = self.theme
        self.text(cr, "Tracker", width / 2, 14, t.text, 11, bold=True, align=0.5)
        cx, cy = width / 2, (height + 24) / 2
        radius = min(width, height - 24) / 2 - 10
        if radius < 20:
            return
        if self.dbm is not None:
            r = radius * min(100, max(3, -self.dbm)) / 100
            color = rgb(trace(t, self.color_index))
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source_rgba(*color, 0.3)
            cr.fill_preserve()
            cr.set_source_rgb(*color)
            cr.set_line_width(3)
            cr.stroke()
        cr.set_line_width(1)
        cr.set_source_rgb(*rgb(t.border))
        for level in range(20, 101, 20):
            cr.arc(cx, cy, radius * level / 100, 0, 2 * math.pi)
            cr.stroke()
        for i in range(4):
            dx = radius * math.cos(i * math.pi / 4)
            dy = radius * math.sin(i * math.pi / 4)
            cr.move_to(cx - dx, cy - dy)
            cr.line_to(cx + dx, cy + dy)
            cr.stroke()
        for level in range(20, 101, 20):
            self.text(cr, f"-{level}", cx + 3, cy - radius * level / 100 + 8,
                      t.text, 8)

    def describe(self, x, y):
        return ("The disc shrinks towards the centre as the signal gets "
                "stronger, that is, as you get closer.")
