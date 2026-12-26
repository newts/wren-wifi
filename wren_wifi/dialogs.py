"""Small dialogs shared by the windows."""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def message(parent, title, detail="", kind=Gtk.MessageType.ERROR):
    dialog = Gtk.MessageDialog(transient_for=parent, modal=True,
                               message_type=kind, text=title,
                               buttons=Gtk.ButtonsType.CLOSE)
    dialog.format_secondary_text(detail)
    dialog.connect("response", lambda d, _r: d.destroy())
    dialog.show()
    return dialog


def choose_file(parent, title, save_as=None, pattern=None):
    """Returns a path or None. Give save_as (a file name) to save."""
    saving = save_as is not None
    dialog = Gtk.FileChooserDialog(
        title=title, transient_for=parent, modal=True,
        action=Gtk.FileChooserAction.SAVE if saving
        else Gtk.FileChooserAction.OPEN)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                       "Save" if saving else "Open", Gtk.ResponseType.ACCEPT)
    dialog.set_default_response(Gtk.ResponseType.ACCEPT)
    if saving:
        dialog.set_do_overwrite_confirmation(True)
        dialog.set_current_name(save_as)
    if pattern:
        for label, glob in ((pattern, pattern), ("All files", "*")):
            choice = Gtk.FileFilter()
            choice.set_name(label)
            choice.add_pattern(glob)
            dialog.add_filter(choice)
    path = (dialog.get_filename()
            if dialog.run() == Gtk.ResponseType.ACCEPT else None)
    dialog.destroy()
    return path
