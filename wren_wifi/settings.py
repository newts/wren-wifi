"""Remembered choices, in ~/.config/wren-wifi/settings.json."""

import json
import os

DEFAULTS = {"theme": "dark", "mode": "normal", "hunt": "1, 6, 11",
            "admin": False, "age_out": False, "fullscreen": False, "interface": "",
            "width": 1180, "height": 680}


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "wren-wifi", "settings.json")


def load():
    result = dict(DEFAULTS)
    try:
        with open(path(), encoding="utf-8") as f:
            saved = json.load(f)
        # Ignore anything unknown or of the wrong type.
        result.update({k: v for k, v in saved.items()
                       if k in DEFAULTS and type(v) is type(DEFAULTS[k])})
    except (OSError, ValueError, AttributeError):
        pass
    return result


def save(values):
    try:
        os.makedirs(os.path.dirname(path()), exist_ok=True)
        temporary = path() + ".new"
        with open(temporary, "w", encoding="utf-8") as f:
            json.dump(values, f, indent=1)
        os.replace(temporary, path())
    except OSError:
        pass        # a read-only home must not stop the app
