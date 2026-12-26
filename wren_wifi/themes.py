"""The four colour themes, for both the widgets and the charts."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    label: str
    dark: bool
    page: str           # window background
    surface: str        # tables, charts, entries
    raised: str         # buttons, headers
    text: str
    muted: str
    grid: str
    border: str
    accent: str         # selection, focus
    on_accent: str
    stop: str           # the Stop button
    on_stop: str
    traces: tuple       # network colours, in fixed order
    border_width: int = 1


THEMES = {t.name: t for t in (
    Theme("dark", "_Dark", True,
          page="#0c0c0e", surface="#141416", raised="#26262a",
          text="#efefef", muted="#a6a6ab", grid="#303034", border="#47474d",
          accent="#2468b8", on_accent="#ffffff",
          stop="#c42f30", on_stop="#ffffff",
          traces=("#338ced", "#e76624", "#00a888", "#d28e05",
                  "#e24d8b", "#0aac23", "#9887ef", "#eb6263")),
    # Night vision: nothing on screen carries blue or strong green light.
    Theme("red", "_Red", True,
          page="#080000", surface="#120000", raised="#2e0503",
          text="#ff6552", muted="#cf4a3a", grid="#360906", border="#6e1810",
          accent="#8a1408", on_accent="#ffd0c4",
          stop="#ff5a45", on_stop="#120000",
          traces=("#ff4a38", "#ff9a6b", "#c62a1c", "#ffc2ab",
                  "#ff7300", "#e85a5a", "#a8482e", "#ffa04a")),
    Theme("green", "_Green", True,
          page="#000602", surface="#001005", raised="#052b10",
          text="#52f56e", muted="#34b850", grid="#0a3315", border="#1a6a30",
          accent="#0c6b28", on_accent="#dcffe2",
          stop="#c8f542", on_stop="#001005",
          traces=("#39f55a", "#c0ff45", "#17a848", "#a6ffbd",
                  "#00d99a", "#86cc2c", "#3c9a5c", "#e0ffa8")),
    Theme("light", "_Light high contrast", False,
          page="#ffffff", surface="#ffffff", raised="#ffffff",
          text="#000000", muted="#262626", grid="#c4c4c4", border="#000000",
          accent="#003a9e", on_accent="#ffffff",
          stop="#b00012", on_stop="#ffffff",
          traces=("#1a50d8", "#b34700", "#007a62", "#8a6100",
                  "#b0126b", "#1d6b00", "#6a2fd0", "#c00d1e"),
          border_width=2),
)}
DEFAULT = "dark"


def get(name):
    return THEMES.get(name, THEMES[DEFAULT])


def rgb(color):
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))


def trace(theme, index):
    return theme.traces[index % len(theme.traces)]


def dash(index, count=8):
    """After the colours run out the line style changes, so the ninth
    network does not look just like the first."""
    return ((), (7, 3), (2, 3))[index // count % 3]


def css(t):
    w = t.border_width
    return f"""
* {{ text-shadow: none; -gtk-icon-shadow: none; }}
window, dialog, .background, box.dialog-vbox, messagedialog, filechooser,
filechooser box, actionbar, actionbar > revealer > box, stack, viewport {{
    background-color: {t.page}; background-image: none; color: {t.text}; }}
label, checkbutton, radiobutton {{ color: {t.text}; }}
.dim {{ color: {t.muted}; }}
.reading {{ font-size: 26px; font-weight: bold; }}

menubar, .menubar {{ background: {t.page}; color: {t.text};
    border-bottom: {w}px solid {t.border}; box-shadow: none; }}
menubar > menuitem {{ padding: 5px 9px; color: {t.text}; }}
menu, .menu, .context-menu {{ background: {t.surface}; color: {t.text};
    border: {w}px solid {t.border}; padding: 3px 0; }}
menu menuitem {{ padding: 5px 9px; color: {t.text}; }}
menubar > menuitem:hover, menu menuitem:hover {{
    background: {t.accent}; box-shadow: none; }}
menubar > menuitem:hover, menu menuitem:hover, menubar > menuitem:hover label,
menu menuitem:hover label, menu menuitem:hover accelerator {{
    color: {t.on_accent}; }}
menuitem accelerator, menuitem:disabled label {{ color: {t.muted}; }}
menuitem check, menuitem radio, checkbutton check, radiobutton radio {{
    background: {t.surface}; color: {t.text}; border: {w}px solid {t.border};
    box-shadow: none; }}
menuitem check:checked, menuitem radio:checked, checkbutton check:checked,
radiobutton radio:checked {{ background: {t.accent}; color: {t.on_accent}; }}
separator {{ background: {t.border}; }}

button {{ background: {t.raised}; color: {t.text}; box-shadow: none;
    border: {w}px solid {t.border}; border-radius: 4px; padding: 4px 10px; }}
button label, button image {{ color: inherit; }}
button:hover {{ border-color: {t.text}; }}
button:active, button:checked {{ background: {t.accent}; color: {t.on_accent}; }}
button:disabled, button:disabled label, entry:disabled,
combobox:disabled label, label:disabled {{ color: {t.muted}; }}
button.start {{ background: {t.accent}; color: {t.on_accent}; font-weight: bold; }}
button.stop {{ background: {t.stop}; color: {t.on_stop}; font-weight: bold; }}
button:focus, checkbutton:focus, combobox button:focus {{
    outline: {w}px solid {t.text}; outline-offset: -4px; }}
entry {{ background: {t.surface}; color: {t.text}; caret-color: {t.text};
    border: {w}px solid {t.border}; box-shadow: none; border-radius: 4px; }}
entry:focus {{ border-color: {t.text}; }}
entry selection, label selection {{ background: {t.accent}; color: {t.on_accent}; }}
entry image {{ color: {t.muted}; }}

treeview.view, list, row, .sidebar, placessidebar, placessidebar list {{
    background-color: {t.surface}; color: {t.text}; }}
treeview.view {{ border-color: {t.grid}; -GtkTreeView-grid-line-width: 1; }}
treeview.view:selected, treeview.view:selected:focus, row:selected,
row:selected label, row:selected image {{
    background-color: {t.accent}; color: {t.on_accent}; }}
treeview.view header button {{ background: {t.raised}; color: {t.text};
    border: 0 solid {t.border}; border-right-width: 1px;
    border-bottom-width: {w}px; border-radius: 0; padding: 4px 5px;
    font-weight: bold; }}
treeview.view header button:hover {{ background: {t.accent}; color: {t.on_accent}; }}
scrolledwindow.framed {{ border: {w}px solid {t.border}; }}
scrollbar, scrollbar trough {{ background: {t.page}; border: none; }}
scrollbar slider {{ background: {t.muted}; border: 2px solid {t.page};
    min-width: 8px; min-height: 8px; border-radius: 6px; }}
scrollbar slider:hover {{ background: {t.text}; }}
paned > separator {{ background: {t.border}; background-image: none;
    min-height: 5px; min-width: 5px; }}
.status {{ border-top: {w}px solid {t.border}; padding: 3px 8px; }}
.chart {{ border: {w}px solid {t.border}; }}
tooltip, tooltip.background {{ background-color: {t.surface}; color: {t.text};
    border: {w}px solid {t.border}; }}
tooltip label {{ color: {t.text}; }}
headerbar {{ background: {t.raised}; color: {t.text};
    border-bottom: {w}px solid {t.border}; }}
"""
