"""The telemetry window: one network followed over time."""

import csv
import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

from .charts import HistoryChart, Tracker  # noqa: E402
from .dialogs import choose_file, message  # noqa: E402

HEADER = ["macAddr", "SSID", "Strength", "Timestamp"]
MAX_ROWS = 5000


class TelemetryWindow(Gtk.Window):
    def __init__(self, parent, theme, net):
        super().__init__(title=f"Telemetry - {net.name}")
        self.set_icon_name("wren-wifi")
        self.set_default_size(860, 560)
        self.set_transient_for(parent)
        self.key = net.key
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

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=8)
        box.pack_start(charts, True, True, 0)
        box.pack_start(bar, False, False, 0)
        box.pack_start(table, True, True, 0)
        self.add(box)
        self.connect("destroy", lambda _w: self._close_stream())
        self.add_sample(net)

    def set_theme(self, theme):
        self.history.set_theme(theme)
        self.tracker.set_theme(theme)

    def add_sample(self, net):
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
               net.last_seen.strftime("%m/%d/%Y %H:%M:%S")]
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
