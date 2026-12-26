"""The main window."""

import datetime
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from . import __version__, files, oui, settings, themes  # noqa: E402
from .channels import parse_hunt_list  # noqa: E402
from .charts import ChannelChart, SignalCell  # noqa: E402
from .dialogs import choose_file, message  # noqa: E402
from .model import NetworkList  # noqa: E402
from .scanner import Scanner, interfaces  # noqa: E402
from .telemetry import START_SPEED, TelemetryWindow  # noqa: E402

AGE_LIMIT = datetime.timedelta(minutes=3)

# Column ids in the list store
(KEY, SWATCH, COLOR, MAC, VENDOR, SSID, SECURITY, CHANNEL_TEXT, CHANNEL,
 FREQ, SIGNAL, WIDTH, UTIL, STATIONS, WEIGHT) = range(15)
TYPES = (str, str, str, str, str, str, str, str, int,
         int, int, int, float, int, int)

# title, text column, sort column, align right, width in characters
COLUMNS = (
    ("MAC address", MAC, MAC, False, 0), ("Vendor", VENDOR, VENDOR, False, 9),
    ("SSID", SSID, SSID, False, 16), ("Security", SECURITY, SECURITY, False, 0),
    ("Chan", CHANNEL_TEXT, CHANNEL, True, 0), ("MHz", FREQ, FREQ, True, 0),
    ("dBm", SIGNAL, SIGNAL, True, 0), ("Width", WIDTH, WIDTH, True, 0),
    ("Use %", UTIL, UTIL, True, 0), ("Stns", STATIONS, STATIONS, True, 0),
)
TIPS = {"dBm": "Signal strength; closer to 0 is stronger",
        "Use %": "How busy the access point says its channel is",
        "Stns": "Connected stations, as told by the access point"}


class MainWindow(Gtk.ApplicationWindow):
    def __init__(self, app, options):
        super().__init__(application=app, title="Wren WiFi")
        self.options = options
        self.settings = settings.load()
        if options.theme:
            self.settings["theme"] = options.theme
        self.theme = themes.get(self.settings["theme"])
        self.networks = NetworkList()
        self.rows = {}              # key -> row in the store
        self.telemetry = {}         # key -> window
        self.focus = None           # telemetry window that has the adapter
        self.resume = False         # go back to the main scan after that?
        self.drawn = 0.0
        self.vendors = {}
        self.selected = None
        self.scanner = Scanner(
            lambda *a: GLib.idle_add(self._on_result, *a),
            lambda *a: GLib.idle_add(self._on_error, *a))

        self.set_icon_name("wren-wifi")
        self.set_default_size(self.settings["width"], self.settings["height"])
        if self.settings["fullscreen"] or options.fullscreen:
            self.fullscreen()
        self.connect("window-state-event", self._on_state)
        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), self.css,
            Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self._build()
        self.apply_theme(self.theme.name)
        self.refresh_interfaces()
        self.connect("delete-event", self._on_close)
        GLib.timeout_add_seconds(5, self._on_timer)
        threading.Thread(target=self._load_vendors, daemon=True).start()

    # ---- building -------------------------------------------------------

    def _build(self):
        self.accels = Gtk.AccelGroup()
        self.add_accel_group(self.accels)
        self.charts = {band: ChannelChart(self.theme, band, self._on_pick)
                       for band in ("2.4", "5", "6")}
        self.chart_frames = {}
        chart_row = Gtk.Box(spacing=6)
        for band, chart in self.charts.items():
            frame = Gtk.Box()
            frame.get_style_context().add_class("chart")
            chart.set_size_request(200, 130)
            frame.pack_start(chart, True, True, 0)
            chart_row.pack_start(frame, True, True, 0)
            self.chart_frames[band] = frame

        self.paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        self.paned.set_wide_handle(True)
        self.paned.pack1(self._build_table(), True, False)
        self.paned.pack2(chart_row, True, False)
        self.paned.set_position(int(self.settings["height"] * 0.46))

        self.status = Gtk.Label(label="Ready", xalign=0)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.get_style_context().add_class("status")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=6)
        body.pack_start(self._build_toolbar(), False, False, 0)
        body.pack_start(self.paned, True, True, 0)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.pack_start(self._build_menu(), False, False, 0)
        box.pack_start(body, True, True, 0)
        box.pack_start(self.status, False, False, 0)
        self.add(box)
        box.show_all()
        # 6 GHz only takes up room once something is heard there.
        self.chart_frames["6"].hide()
        self._on_mode()

    def _build_menu(self):
        bar = Gtk.MenuBar()

        def menu(title, parent=bar):
            item = Gtk.MenuItem(label=title, use_underline=True)
            child = Gtk.Menu()
            item.set_submenu(child)
            parent.append(item)
            return child

        def add(parent, title, action, key=None, item=None):
            item = item or Gtk.MenuItem(label=title, use_underline=True)
            item.connect("activate", lambda _i: action())
            if key:
                value, mods = Gtk.accelerator_parse(key)
                item.add_accelerator("activate", self.accels, value, mods,
                                     Gtk.AccelFlags.VISIBLE)
            parent.append(item)
            return item

        file_menu = menu("_File")
        load = menu("_Import", file_menu)
        add(load, "_CSV...", lambda: self._import(files.import_csv, "*.csv"))
        add(load, "_JSON...", lambda: self._import(files.import_json, "*.json"))
        add(load, "Saved _iw scan...", lambda: self._import(files.import_iw, None))
        save = menu("_Export", file_menu)
        add(save, "_CSV...", lambda: self._export(files.export_csv, "csv"))
        add(save, "_JSON...", lambda: self._export(files.export_json, "json"))
        file_menu.append(Gtk.SeparatorMenuItem())
        add(file_menu, "C_lear list", self.clear, "<Control>l")
        add(file_menu, "_Quit", self.close, "<Control>q")

        scan_menu = menu("_Scan")
        add(scan_menu, "_Start / stop", self._toggle_scan, "F5")
        add(scan_menu, "_Refresh interfaces", self.refresh_interfaces)
        self.admin = Gtk.CheckMenuItem(label="_Administrator scanning",
                                       use_underline=True)
        self.admin.set_active(self.settings["admin"])
        self.admin.set_tooltip_text(
            "Faster scans, straight from the adapter. Asks for your password. "
            "Hunt mode always uses this.")
        self.admin.connect("toggled", lambda _i: self._restart())
        scan_menu.append(self.admin)

        network_menu = menu("_Network")
        self._network_items(network_menu, add, True)
        self.context = Gtk.Menu()
        self._network_items(self.context, add, False)
        self.context.show_all()
        self.context.attach_to_widget(self.view)

        self.full = Gtk.CheckMenuItem(label="_Full screen", use_underline=True)
        self.full.set_active(self.settings["fullscreen"]
                             or self.options.fullscreen)
        add(menu("_View"), "", self._set_fullscreen, "F11", self.full)

        theme_menu = menu("_Theme")
        first = None
        for theme in themes.THEMES.values():
            item = Gtk.RadioMenuItem(label=theme.label, use_underline=True,
                                     group=first)
            first = first or item
            item.set_active(theme is self.theme)
            item.connect("toggled", lambda i, name=theme.name:
                         i.get_active() and self.apply_theme(name))
            theme_menu.append(item)

        add(menu("_Help"), "_About", self._about)
        return bar

    def _network_items(self, menu, add, keys):
        add(menu, "_Telemetry", self.open_telemetry, keys and "<Control>t")
        add(menu, "_Copy", self._copy, keys and "<Control>c")
        add(menu, "_Remove from list", self._remove, keys and "Delete")

    def _build_toolbar(self):
        self.interface = Gtk.ComboBoxText()
        self.scan_button = Gtk.Button(label="Start scanning")
        self.scan_button.set_size_request(120, -1)
        self.scan_button.connect("clicked", lambda _b: self._toggle_scan())
        self.mode = Gtk.ComboBoxText()
        self.mode.append("normal", "Normal")
        self.mode.append("hunt", "Hunt")
        self.mode.set_active_id(self.settings["mode"])
        if self.mode.get_active_id() is None:
            self.mode.set_active_id("normal")
        self.mode.set_tooltip_text(
            "Normal sweeps every channel. Hunt scans only the channels you "
            "list, for much quicker updates.")
        self.mode.connect("changed", lambda _c: self._on_mode())
        self.hunt = Gtk.Entry(text=self.settings["hunt"], width_chars=12)
        self.hunt.set_tooltip_text(
            "Channels or MHz, for example 1, 6, 36-48, 5180. "
            "Write 6 GHz channels as 6g5.")
        self.hunt.connect("activate", lambda _e: self.start())
        self.age_out = Gtk.CheckButton(label="Hide after 3 min")
        self.age_out.set_tooltip_text(
            "Remove networks not seen in the past 3 minutes")
        self.age_out.set_active(self.settings["age_out"])
        self.age_out.connect("toggled", lambda _c: self._expire())

        bar = Gtk.Box(spacing=6)
        for widget in (Gtk.Label(label="Interface"), self.interface,
                       self.scan_button, Gtk.Label(label="Mode"), self.mode,
                       self.hunt):
            bar.pack_start(widget, False, False, 0)
        bar.pack_end(self.age_out, False, False, 0)
        return bar

    def _build_table(self):
        self.store = Gtk.ListStore(*TYPES)
        self.store.set_sort_column_id(SIGNAL, Gtk.SortType.DESCENDING)
        self.view = Gtk.TreeView(model=self.store)
        self.view.set_grid_lines(Gtk.TreeViewGridLines.HORIZONTAL)
        self.view.set_search_column(SSID)
        swatch = Gtk.TreeViewColumn("", Gtk.CellRendererText(),
                                    text=SWATCH, foreground=COLOR)
        self.view.append_column(swatch)
        for title, text, sort, right, chars in COLUMNS:
            cell = Gtk.CellRendererText(xalign=1 if right else 0)
            if chars:
                cell.set_property("ellipsize", Pango.EllipsizeMode.END)
                cell.set_property("width-chars", chars)
            column = Gtk.TreeViewColumn(title, cell, text=text, weight=WEIGHT)
            if text in (UTIL, STATIONS):
                column.set_cell_data_func(cell, self._format, text)
            column.set_sort_column_id(sort)
            column.set_resizable(True)
            column.set_expand(text == SSID)
            column.set_alignment(1 if right else 0)
            self.view.append_column(column)
            if title in TIPS:
                column.get_button().set_tooltip_text(TIPS[title])
        self.bars = SignalCell(self.networks, self.theme)
        bar = Gtk.TreeViewColumn("RSSI", self.bars, key=KEY)
        bar.set_resizable(True)
        bar.set_expand(True)
        bar.set_sort_column_id(SIGNAL)
        self.view.append_column(bar)
        bar.get_button().set_tooltip_text(
            "Latest signal strength; a full bar is -30 dBm or better")
        self.view.get_selection().connect("changed", self._on_select)
        self.view.connect("row-activated", lambda *_a: self.open_telemetry())
        self.view.connect("button-press-event", self._on_table_button)
        scroll = Gtk.ScrolledWindow()
        scroll.get_style_context().add_class("framed")
        scroll.set_size_request(-1, 110)
        scroll.add(self.view)
        return scroll

    @staticmethod
    def _format(_column, cell, model, row, which):
        value = model[row][which]
        # Negative means that the access point does not say.
        cell.set_property("text", "-" if value < 0 else f"{value:.0f}")

    # ---- full screen ----------------------------------------------------

    def _set_fullscreen(self):
        """Hides the desktop's panels and title bar, here and in telemetry."""
        for window in [self, *self.telemetry.values()]:
            if self.full.get_active():
                window.fullscreen()
            else:
                window.unfullscreen()

    def _on_state(self, _window, event):
        # The desktop can change it too; keep the menu's tick right.
        if event.changed_mask & Gdk.WindowState.FULLSCREEN:
            self.full.set_active(
                bool(event.new_window_state & Gdk.WindowState.FULLSCREEN))

    # ---- theme ----------------------------------------------------------

    def apply_theme(self, name):
        self.theme = themes.get(name)
        self.settings["theme"] = self.theme.name
        gtk = Gtk.Settings.get_default()
        gtk.set_property("gtk-theme-name", "Adwaita")
        gtk.set_property("gtk-application-prefer-dark-theme", self.theme.dark)
        self.css.load_from_data(themes.css(self.theme).encode())
        self.bars.theme = self.theme
        for chart in self.charts.values():
            chart.set_theme(self.theme)
        for window in self.telemetry.values():
            window.set_theme(self.theme)
        for key, row in self.rows.items():
            self.store[row][COLOR] = self._color(self.networks.items[key])
        self._save()

    def _color(self, net):
        return themes.trace(self.theme, net.color_index)

    # ---- scanning -------------------------------------------------------

    def refresh_interfaces(self):
        current = (self.interface.get_active_text() or self.options.interface
                   or self.settings["interface"])
        self.interface.remove_all()
        found = interfaces()
        for name in found:
            self.interface.append(name, name)
        self.interface.set_active_id(current)
        if self.interface.get_active() < 0 and found:
            self.interface.set_active(0)
        if not found:
            self.say("No WiFi interface found. Plug one in and choose "
                     "Scan > Refresh interfaces.")
        self._sync()

    def _on_mode(self):
        hunting = self.mode.get_active_id() == "hunt"
        self.hunt.set_visible(hunting)

    def _toggle_scan(self):
        if self.scanner.running:
            self.stop()
        else:
            self.start()

    def _restart(self):
        if self.scanner.running:
            self.start()

    def start(self):
        name = self.interface.get_active_text()
        if not name:
            message(self, "No WiFi interface found",
                    "Plug one in and choose Scan > Refresh interfaces.")
            return
        freqs = []
        if self.mode.get_active_id() == "hunt":
            try:
                freqs = parse_hunt_list(self.hunt.get_text())
            except ValueError as error:
                message(self, "Check the channel list", str(error))
                return
        self._end_focus()
        self.scanner.start(name, freqs, self.admin.get_active())
        self.say(f"Scanning on {name}...")
        self._sync()
        self._save()

    def _end_focus(self):
        window, self.focus = self.focus, None
        if window:
            window.show_speed(0)

    def _on_speed(self, window, speed, period):
        """A telemetry window asks for the adapter, or gives it back."""
        if speed == 0:
            if window is self.focus:
                self._end_focus()
                if self.resume:
                    self.start()
                else:
                    self.stop()
            return
        name = self.interface.get_active_text()
        net = self.networks.items.get(window.key)
        if not name or net is None:
            message(window, "Cannot scan this network",
                    "It is no longer in the list." if name
                    else "No WiFi interface found.")
            return
        if self.focus is None:
            self.resume = self.scanner.running
        elif self.focus is not window:
            self._end_focus()
        self.focus = window
        self.scanner.start(name, [net.frequency], True, period)
        window.show_speed(speed)
        self.say(f"Following {net.name} on channel {net.channel}. "
                 "Other channels are paused.")
        self._sync()

    def stop(self):
        self._end_focus()
        self.scanner.stop()
        self.say(f"Stopped. {len(self.networks.items)} networks in the list.")
        self._sync()

    def _sync(self):
        running = self.scanner.running
        style = self.scan_button.get_style_context()
        style.remove_class("start" if running else "stop")
        style.add_class("stop" if running else "start")
        self.scan_button.set_label("Stop scanning" if running
                                   else "Start scanning")
        self.scan_button.set_sensitive(running
                                       or self.interface.get_active() >= 0)
        for widget in (self.interface, self.mode, self.hunt):
            widget.set_sensitive(not running)

    def _on_result(self, token, networks):
        if token == self.scanner.token and self.scanner.running:
            self.add_networks(networks)
            if self.focus:
                return
            now = datetime.datetime.now()
            self.say(f"Last scan {now:%H:%M:%S}: {len(networks)} networks heard, "
                     f"{len(self.networks.items)} in the list.")

    def _on_error(self, token, text):
        if token == self.scanner.token and self.scanner.running:
            if self.focus:
                # Only the fast scan failed, say because no password was
                # given. Carry on with what was running before it.
                window = self.focus
                window.request(0)
                message(window, "Could not scan faster", text)
                return
            self.stop()
            self.say("Scanning stopped: " + text.splitlines()[0])
            message(self, "Scanning stopped", text)

    # ---- the list -------------------------------------------------------

    def add_networks(self, networks):
        for net in self.networks.merge(networks):
            net.vendor = net.vendor or oui.lookup(self.vendors, net.bssid)
            values = [
                net.key, "\u25cf", self._color(net), net.bssid, net.vendor,
                net.name, net.security, net.channel_text,
                net.channel, net.frequency, net.signal, net.width,
                net.utilization, net.stations,
                Pango.Weight.BOLD if net.associated else Pango.Weight.NORMAL]
            row = self.rows.get(net.key)
            if row is None:
                self.rows[net.key] = self.store.append(values)
            else:
                self.store.set(row, list(range(len(values))), values)
            if net.key in self.telemetry:
                self.telemetry[net.key].add_sample(net)
        self._expire()
        # Ten full redraws a second would only keep a small Pi busy.
        if not self.focus or time.monotonic() - self.drawn > 0.5:
            self._draw()

    def _draw(self):
        self.drawn = time.monotonic()
        networks = list(self.networks.items.values())
        for chart in self.charts.values():
            chart.show(networks, self.selected)
        self.chart_frames["6"].set_visible(any(n.band == "6" for n in networks))

    def _drop(self, key):
        self.networks.remove(key)
        row = self.rows.pop(key, None)
        if row is not None:
            self.store.remove(row)

    def _expire(self):
        # While stopped, or listening to one channel, other networks cannot be
        # seen again, so keep the list as it is.
        if (self.age_out.get_active() and self.scanner.running
                and not self.focus):
            for key in self.networks.expired(AGE_LIMIT):
                self._drop(key)
            self._draw()

    def _on_timer(self):
        self._expire()
        return True

    def clear(self):
        self.networks.clear()
        self.rows.clear()
        self.store.clear()
        self._draw()
        self.say("List cleared.")

    def _on_select(self, selection):
        model, row = selection.get_selected()
        self.selected = model[row][KEY] if row else None
        self._draw()

    def _on_pick(self, key, double):
        if key in self.rows:
            path = self.store.get_path(self.rows[key])
            self.view.get_selection().select_path(path)
            self.view.scroll_to_cell(path, None, False, 0, 0)
            if double:
                self.open_telemetry()

    def _on_table_button(self, view, event):
        if event.button != 3:
            return False
        hit = view.get_path_at_pos(int(event.x), int(event.y))
        if hit:
            view.get_selection().select_path(hit[0])
            self.context.popup_at_pointer(event)
        return True

    def _current(self):
        net = self.networks.items.get(self.selected)
        if net is None:
            self.say("Select a network in the table first.")
        return net

    def open_telemetry(self):
        net = self._current()
        if net is None:
            return None
        window = self.telemetry.get(net.key)
        if window is None:
            window = TelemetryWindow(self, self.theme, net, self._on_speed)
            self.telemetry[net.key] = window
            window.connect("destroy", self._on_telemetry_closed)
            window.show_all()
            if self.full.get_active():
                window.fullscreen()
            # Go fast at once when that needs no password prompt.
            if self.scanner.running and self.scanner.helper.ready:
                window.request(START_SPEED)
        window.present()
        return window

    def _on_telemetry_closed(self, window):
        self.telemetry.pop(window.key, None)
        if window is self.focus:
            self.focus = None
            if self.resume:
                self.start()
            else:
                self.stop()

    def _copy(self):
        # Ctrl+C in the channel box should still copy from the box.
        focus = self.get_focus()
        if isinstance(focus, Gtk.Editable) and focus.get_selection_bounds():
            focus.copy_clipboard()
            return
        net = self._current()
        if net:
            text = "\t".join(str(v) for v in (
                net.bssid, net.vendor, net.name, net.security, net.cipher,
                net.channel_text, net.frequency, net.signal, net.width))
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(text, -1)
            self.say(f"Copied {net.name}.")

    def _remove(self):
        focus = self.get_focus()
        if isinstance(focus, Gtk.Entry):
            focus.emit("delete-from-cursor", Gtk.DeleteType.CHARS, 1)
            return
        net = self._current()
        if net:
            self._drop(net.key)
            self._draw()
            self.say(f"Removed {net.name}. It returns if it is heard again.")

    # ---- files ----------------------------------------------------------

    def load_file(self, path, reader=files.import_any):
        try:
            found = reader(path)
        except (OSError, files.FileError) as error:
            message(self, "Could not open the file", str(error))
            return
        if self.scanner.running:
            self.stop()
        self.clear()
        self.add_networks(found)
        self.say(f"Opened {path}: {len(self.networks.items)} networks.")

    def _import(self, reader, pattern):
        path = choose_file(self, "Import networks", pattern=pattern)
        if path:
            self.load_file(path, reader)

    def _export(self, writer, extension):
        if not self.networks.items:
            self.say("There is nothing to export yet.")
            return
        name = f"wifi-{datetime.datetime.now():%Y%m%d-%H%M%S}.{extension}"
        path = choose_file(self, "Export networks", name, "*." + extension)
        if not path:
            return
        try:
            # Same order as on screen.
            writer(path, [self.networks.items[r[KEY]] for r in self.store])
            self.say(f"Saved {path}")
        except OSError as error:
            message(self, "Could not save the file", str(error))

    # ---- the rest -------------------------------------------------------

    def _load_vendors(self):
        table = oui.load()
        GLib.idle_add(self._vendors_ready, table)

    def _vendors_ready(self, table):
        self.vendors = table
        for key, row in self.rows.items():
            net = self.networks.items[key]
            net.vendor = net.vendor or oui.lookup(table, net.bssid)
            self.store[row][VENDOR] = net.vendor

    def say(self, text):
        self.status.set_text(text)

    def _about(self):
        dialog = Gtk.AboutDialog(
            transient_for=self, modal=True, program_name="Wren WiFi",
            version=__version__, logo_icon_name="wren-wifi",
            comments="A small WiFi monitor for Linux.\n"
                     "Modelled on Sparrow-WiFi by ghostop14.",
            license_type=Gtk.License.GPL_3_0)
        dialog.connect("response", lambda d, _r: d.destroy())
        dialog.show()

    def _save(self):
        self.settings.update(
            mode=self.mode.get_active_id(), hunt=self.hunt.get_text(),
            admin=self.admin.get_active(), age_out=self.age_out.get_active(),
            interface=(self.interface.get_active_text()
                       or self.settings["interface"]))
        settings.save(self.settings)

    def _on_close(self, *_args):
        self.settings["fullscreen"] = self.full.get_active()
        if not self.is_maximized() and not self.full.get_active():
            self.settings["width"], self.settings["height"] = self.get_size()
        self._save()
        self.focus = None
        self.scanner.close()
        for window in list(self.telemetry.values()):
            window.destroy()
        return False
