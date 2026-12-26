"""The telemetry window: one network followed over time."""

import csv
import re
import time
from collections import deque

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .charts import HistoryChart, Tracker  # noqa: E402
from .dialogs import choose_file, message  # noqa: E402

HEADER = ["macAddr", "SSID", "Strength", "Timestamp"]
MAX_ROWS = 5000
# Label and seconds between scans. The first follows the main window's scan;
# the others make the adapter listen to this network's channel only.
SPEEDS = (("Normal", None), ("1 per second", 1.0), ("2 per second", 0.5),
          ("5 per second", 0.2), ("10 per second", 0.1))
START_SPEED = 3


class TelemetryWindow(Gtk.Window):
    def __init__(self, parent, theme, net, on_speed):
        super().__init__(title=f"Telemetry - {net.name}")
        self.set_icon_name("wren-wifi")
        self.set_default_size(860, 560)
        self.set_transient_for(parent)
        self.key = net.key
        self.on_speed = on_speed        # (window, seconds or None)
        self.speed = 0
        self.arrivals = deque(maxlen=20)
        self.stream = None
        self.levels = [0, 0, 0, 0]      # count, sum, min, max

        self.history = HistoryChart(theme)
        self.tracker = Tracker(theme)
        self.history.color_index = self.tracker.color_index = net.color_index
        self.history.set_size_request(320, 200)
        self.tracker.set_size_request(220, 200)
        charts = Gtk.Box(spacing=8)
        for chart, grow in ((self.history, True), (self.tracker, False)):
            frame = Gtk.Box()
            frame.get_style_context().add_class("chart")
            frame.pack_start(chart, True, True, 0)
            charts.pack_start(frame, grow, True, 0)

        self.reading = Gtk.Label(label="-")
        self.reading.get_style_context().add_class("reading")
        self.summary = Gtk.Label(xalign=0)
        self.summary.get_style_context().add_class("dim")
        self.pause = Gtk.ToggleButton(label="Pause table")
        export = Gtk.Button(label="Export table...")
        self.streaming = Gtk.ToggleButton(label="Streaming save...")
        self.streaming.set_tooltip_text(
            "Write every new sample straight to a CSV file")
        export.connect("clicked", self._on_export)
        self._stream_signal = self.streaming.connect("toggled", self._on_stream)
        bar = Gtk.Box(spacing=8)
        bar.pack_start(self.reading, False, False, 4)
        bar.pack_start(self.summary, True, True, 4)
        for button in (self.pause, export, self.streaming):
            bar.pack_start(button, False, False, 0)

        self.rows = Gtk.ListStore(str, str, int, str)
        view = Gtk.TreeView(model=self.rows)
        view.set_grid_lines(Gtk.TreeViewGridLines.HORIZONTAL)
        for i, title in enumerate(("MAC address", "SSID", "Signal (dBm)", "Time")):
            cell = Gtk.CellRendererText(xalign=1 if i == 2 else 0)
            column = Gtk.TreeViewColumn(title, cell, text=i)
            column.set_expand(i == 1)
            column.set_resizable(True)
            view.append_column(column)
        table = Gtk.ScrolledWindow()
        table.get_style_context().add_class("framed")
        table.add(view)
        self.scroll = table.get_vadjustment()

        self.slower = Gtk.Button(label="\u2212 Slower")
        self.faster = Gtk.Button(label="+ Faster")
        self.slower.set_tooltip_text(
            "Scan less often. The slowest step goes back to the main scan.")
        self.faster.set_tooltip_text(
            "Scan only this network's channel, more often. The main list pauses "
            "for other channels, and your own WiFi may slow down.")
        self.slower.connect("clicked", lambda _b: self._step(-1))
        self.faster.connect("clicked", lambda _b: self._step(1))
        self.speed_label = Gtk.Label(width_chars=13)
        self.rate = Gtk.Label(xalign=0)
        self.rate.get_style_context().add_class("dim")
        speed_bar = Gtk.Box(spacing=8)
        for widget in (Gtk.Label(label="Scan speed"), self.slower,
                       self.speed_label, self.faster, self.rate):
            speed_bar.pack_start(widget, False, False, 0)
        close = Gtk.Button(label="Close")
        close.set_tooltip_text("Escape")
        close.connect("clicked", lambda _b: self.close())
        speed_bar.pack_end(close, False, False, 0)
        self.connect("key-press-event", self._on_key)
        self.details = Gtk.Label(xalign=0, wrap=True, selectable=True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=8)
        box.pack_start(self.details, False, False, 0)
        box.pack_start(speed_bar, False, False, 0)
        box.pack_start(charts, True, True, 0)
        box.pack_start(bar, False, False, 0)
        box.pack_start(table, True, True, 0)
        self.add(box)
        self.connect("destroy", lambda _w: self._close_stream())
        self.show_speed(0)
        self.add_sample(net)
        self.set_focus(self.faster)
        timer = GLib.timeout_add(1000, self._show_rate)
        self.connect("destroy", lambda _w: GLib.source_remove(timer))

    def _on_key(self, _window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return False

    def _step(self, change):
        speed = max(0, min(len(SPEEDS) - 1, self.speed + change))
        self.request(speed)

    def request(self, speed):
        """Ask the main window for a speed; it answers with show_speed()."""
        self.on_speed(self, speed, SPEEDS[speed][1])

    def show_speed(self, speed):
        self.speed = speed
        self.arrivals.clear()
        self.since = time.monotonic()
        self.speed_label.set_text(SPEEDS[speed][0])
        self.slower.set_sensitive(speed > 0)
        self.faster.set_sensitive(speed < len(SPEEDS) - 1)
        self._show_rate()

    def _show_rate(self):
        """What is really being received, which can be less than asked for."""
        times, now = self.arrivals, time.monotonic()
        quiet = now - (times[-1] if times else self.since)
        if quiet > (3 if self.speed else 15):
            text = f"nothing heard for {quiet:.0f} s"
        elif self.speed and len(times) > 2:
            text = f"receiving {(len(times) - 1) / (times[-1] - times[0]):.1f} per second"
        else:
            text = ""
        self.rate.set_text(text)
        return True

    def set_theme(self, theme):
        self.history.set_theme(theme)
        self.tracker.set_theme(theme)

    def add_sample(self, net):
        self.arrivals.append(time.monotonic())
        self.details.set_text(
            f"{net.name}    {net.bssid}    {net.vendor or 'unknown vendor'}\n"
            f"{net.security}    cipher {net.cipher or 'none'}    "
            f"first seen {self._time(net.first_seen)}    "
            f"last seen {self._time(net.last_seen)}")
        self.history.add(net.last_seen, net.signal)
        self.tracker.set_level(net.signal)
        count, total, low, high = self.levels
        low = min(low, net.signal) if count else net.signal
        high = max(high, net.signal) if count else net.signal
        self.levels = [count + 1, total + net.signal, low, high]
        self.reading.set_text(f"{net.signal} dBm")
        self.summary.set_text(
            f"channel {net.channel_text}\n"
            f"min {low}   avg {(total + net.signal) / (count + 1):.0f}   max {high}")
        row = [net.bssid, net.name, net.signal,
               net.last_seen.strftime("%m/%d/%Y %H:%M:%S.%f")[:-5]]
        if not self.pause.get_active():
            at_top = self.scroll.get_value() < 5
            self.rows.prepend(row)
            if at_top:      # follow new samples unless scrolled away
                GLib.idle_add(self.scroll.set_value, 0)
            if len(self.rows) > MAX_ROWS:
                self.rows.remove(self.rows.iter_nth_child(None, MAX_ROWS))
        if self.stream:
            try:
                csv.writer(self.stream).writerow(row)
                self.stream.flush()
            except OSError as error:
                self._stream_off()
                message(self, "Streaming save stopped", str(error))

    @staticmethod
    def _time(when):
        today = when.date() == when.today().date()
        return when.strftime("%H:%M:%S" if today else "%Y-%m-%d %H:%M:%S")

    def _suggest(self):
        name = re.sub(r"[^\w-]+", "_", self.rows[0][1]) if len(self.rows) else ""
        return f"{name.strip('_') or 'network'}-telemetry.csv"

    def _on_export(self, _button):
        path = choose_file(self, "Export samples", self._suggest(), "*.csv")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                out = csv.writer(f)
                out.writerow(HEADER)
                out.writerows([list(r) for r in self.rows][::-1])
        except OSError as error:
            message(self, "Could not save the file", str(error))

    def _on_stream(self, button):
        if not button.get_active():
            self._close_stream()
            return
        path = choose_file(self, "Stream samples to", self._suggest(), "*.csv")
        try:
            if path:
                self.stream = open(path, "w", newline="", encoding="utf-8")
                csv.writer(self.stream).writerow(HEADER)
        except OSError as error:
            message(self, "Could not save the file", str(error))
        if not self.stream:
            self._stream_off()

    def _stream_off(self):
        self._close_stream()
        with self.streaming.handler_block(self._stream_signal):
            self.streaming.set_active(False)

    def _close_stream(self):
        if self.stream:
            try:
                self.stream.close()
            except OSError:
                pass
            self.stream = None
