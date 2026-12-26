"""Command line and application start."""

import argparse
import os
import sys

from . import APP_ID, __version__, themes


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="wren-wifi", description="A small GTK WiFi monitor.")
    parser.add_argument("file", nargs="?",
                        help="saved scan to open (.csv, .json or iw output)")
    parser.add_argument("-i", "--interface", help="WiFi interface to use")
    parser.add_argument("-s", "--scan", action="store_true",
                        help="start scanning right away")
    parser.add_argument("-t", "--theme", choices=list(themes.THEMES))
    parser.add_argument("-f", "--fullscreen", action="store_true",
                        help="start in full screen (F11 switches it)")
    parser.add_argument("--version", action="version", version=__version__)
    options = parser.parse_args(argv)

    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("PangoCairo", "1.0")
        import cairo  # noqa: F401
        gi.require_foreign("cairo")
        from gi.repository import Gio, Gtk
    except (ImportError, ValueError) as error:
        sys.exit(f"Wren WiFi needs GTK 3 for Python ({error}).\n"
                 "Debian/Raspberry Pi OS: sudo apt install python3-gi "
                 "python3-gi-cairo gir1.2-gtk-3.0")
    if not Gtk.init_check()[0]:
        sys.exit("Wren WiFi needs a graphical desktop.")

    from .window import MainWindow

    icons = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "data")
    Gtk.IconTheme.get_default().prepend_search_path(icons)

    def activate(app):
        window = app.get_active_window()
        if window:
            window.present()
            return
        window = MainWindow(app, options)
        window.present()
        if options.file:
            window.load_file(options.file)
        elif options.scan:
            window.start()

    app = Gtk.Application(application_id=APP_ID,
                          flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", activate)
    return app.run([sys.argv[0]])
