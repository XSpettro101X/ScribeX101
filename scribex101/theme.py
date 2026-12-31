"""Colours, icons and style sheet.

The other colours are derived from the few chosen ones (background, accent, states), shifted as much as needed to keep
the text readable.
"""
import os
import re

from PySide6.QtCore import QByteArray, QRectF, QTemporaryDir, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

DARK = dict(background="#15171c", surface="#1c1f26", input="#22262f", border="#2e333e", text="#e8eaf0", muted="#98a0b0",
            accent="#5b8cff", on_accent="#0c1220", pressed="#7aa2ff", selected="#263555", hover="#232833",
            empty="#8c94a4", suspect="#ff7b7b", translated="#f5a94e", validated="#5fcf8e", other="#a9a4f0")
LIGHT = dict(background="#f3f4f7", surface="#ffffff", input="#ffffff", border="#dcdfe6", text="#1b1e26", muted="#646c7c",
             accent="#2f63e0", on_accent="#ffffff", pressed="#234fbb", selected="#dfe8fd", hover="#f0f3f9",
             empty="#6d7585", suspect="#c93434", translated="#a86108", validated="#1f7d4a", other="#5b54b8")

# background, accent and, where needed, the state colours
THEMES = {"light": LIGHT, "dark": DARK, "paper": dict(background="#f4ecdd", accent="#a5521f"),
          "night": dict(background="#0d1b2a", accent="#ffc93c"),
          "terminal": dict(background="#0b130c", accent="#4fe07a", empty="#7fa389", translated="#e8d35a", validated="#4fe07a"),
          "plum": dict(background="#1f1826", accent="#e58fd0"),
          "contrast": dict(background="#000000", accent="#ffe14d", empty="#ffffff", translated="#ffb000", validated="#5dff9b",
                           suspect="#ff8f8f")}
STATE_KEYS = ("empty", "translated", "validated", "suspect")
# Okabe-Ito colours, distinguishable with the most common forms of colour blindness
COLOUR_BLIND = dict(empty="#8c94a4", translated="#e69f00", validated="#0090d8", suspect="#cc79a7")
ROW_HEIGHTS = {"compact": 25, "normal": 31, "roomy": 42}
# the less common states, with the EET4 tints
RARE = dict(pink="#ffb6c1", lime="#9acd32", sky="#00bfff", magenta="#ff1493", blue="#4169ff", yellow="#ffe600", cyan="#00e5e5")


def _rgb(c):
    c = QColor(c)
    return c.redF(), c.greenF(), c.blueF()


def _mix(a, b, q):
    """a mixed with a share q of b."""
    return "#%02x%02x%02x" % tuple(round(255 * (x * (1 - q) + y * q)) for x, y in zip(_rgb(a), _rgb(b)))


def _luminance(c):
    f = lambda x: x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4
    return sum(k * f(x) for k, x in zip((.2126, .7152, .0722), _rgb(c)))


def contrast(a, b):
    a, b = sorted((_luminance(a), _luminance(b)))
    return (b + .05) / (a + .05)


def _readable(c, backgrounds, minimum):
    """c, lightened or darkened until it is readable on all the given backgrounds."""
    direction = "#ffffff" if contrast("#ffffff", backgrounds[0]) > contrast("#000000", backgrounds[0]) else "#000000"
    for q in range(21):
        x = _mix(c, direction, q / 20)
        if min(contrast(x, s) for s in backgrounds) >= minimum:
            break
    return x


def derive(background, accent, **states):
    is_light = contrast("#000000", background) > contrast("#ffffff", background)
    base = LIGHT if is_light else DARK
    ink = "#000000" if is_light else "#ffffff"
    t = dict(background=background, surface=_mix(background, "#ffffff", .5 if is_light else .035),
             input=_mix(background, "#ffffff", .6 if is_light else .06), hover=_mix(background, ink, .04 if is_light else .07),
             border=_mix(background, ink, .13), text=_readable(_mix(background, ink, .88), [background], 7))
    # the accent is also the background of the primary button, which needs readable text on it
    t["accent"] = _readable(accent, [t["background"], t["surface"]], 3)
    t["on_accent"] = max(("#ffffff", _mix(background, "#000000", .5)), key=lambda c: contrast(c, t["accent"]))
    t["pressed"] = _mix(t["accent"], ink, .18)
    t["selected"] = _mix(t["surface"], t["accent"], .2)
    backgrounds = [t["background"], t["surface"], t["input"], t["selected"]]
    t["text"] = _readable(t["text"], backgrounds, 7)
    t["muted"] = _readable(_mix(background, ink, .55), backgrounds[:3], 4.5)
    for k in (*STATE_KEYS, "other"):
        t[k] = _readable(states.get(k) or base[k], backgrounds[:2], 4.5)
    return t


def _tint(t, k):
    """The background of a row of that colour: as strong as the text allows."""
    for q in (.42, .36, .3, .24, .18, .12, .07, 0):
        x = _mix(t["surface"], t[k], q)
        if contrast(t["text"], x) >= 5.5:
            break
    return x


def compose(pref):
    name = pref.value("theme") or "system"
    t = THEMES.get(name) or system_theme()
    custom = {k: pref.value("colour_" + k) for k in ("background", "accent", *STATE_KEYS)}
    custom = {k: v for k, v in custom.items() if v and QColor(v).isValid()}
    if custom or len(t) < 10:
        t = derive(**({k: t[k] for k in ("background", "accent", *STATE_KEYS) if k in t} | custom))
    t = t | {k: _readable(c, [t["background"], t["surface"]], 3) for k, c in RARE.items()}
    t["tints"] = {k: t["surface"] if k == "empty" else _tint(t, k) for k in (*STATE_KEYS, "other", *RARE)}
    number = lambda k, n: float(pref.value(k) or n)
    scale = min(1.6, max(.8, number("text_size", 100) / 100))
    row_height = ROW_HEIGHTS.get(pref.value("row_height"), ROW_HEIGHTS["normal"])
    return t | dict(scale=scale, row_height=round(row_height * (scale if row_height > 30 else max(scale, .95))),
                    font=re.sub(r'["\\;{}%]', "", pref.value("font") or ""))


def preview(name, width=92, height=56):
    t = system_theme() if name == "system" else THEMES[name]
    t = t if len(t) > 10 else derive(**t)
    px = QPixmap(width * 2, height * 2)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.scale(2, 2)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    def block(x, y, w, h, c, r=2.5):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t[c]))
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)
    block(0, 0, width, height, "background", 7)
    block(8, 9, width - 46, 5, "text")
    block(width - 30, 7, 22, 9, "accent", 4)
    block(8, 22, width - 16, 26, "surface", 4)
    for n, c in enumerate(("empty", "translated", "validated", "suspect")):
        block(14 + 11 * n, 32, 7, 7, c, 3.5)
    block(60, 33, width - 74, 5, "muted")
    p.end()
    px.setDevicePixelRatio(2)
    return px


_ICONS = {
    "open": '<path d="M3 19V6a1 1 0 0 1 1-1h5l2 2.5h8a1 1 0 0 1 1 1V10M3 19l3-8.2a1 1 0 0 1 1-.8h14l-3 9z"/>',
    "save": '<path d="M5 4h11l4 4v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM8 4v5h7V4M8 20v-6h8v6"/>',
    "undo": '<path d="M8 5 4 9l4 4M4 9h10a5 5 0 0 1 0 10h-3"/>',
    "redo": '<path d="m16 5 4 4-4 4M20 9H10a5 5 0 0 0 0 10h3"/>',
    "eraser": '<path d="m8.5 19-4.6-4.6a1.4 1.4 0 0 1 0-2l8-8a1.4 1.4 0 0 1 2 0l5.7 5.7a1.4 1.4 0 0 1 0 2L12.5 19zM8 8.5l7.5 7.5M8.5 19H20"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    "build": '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "theme": '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17a8.5 8.5 0 0 0 0-17z" fill="C"/>',
    "down": '<path d="m7 10 5 5 5-5"/>',
    "fill": '<path d="M5 19 15.5 8.5M14 4.5l.6 1.9 1.9.6-1.9.6-.6 1.9-.6-1.9-1.9-.6 1.9-.6zM19 11l.5 1.5 1.5.5-1.5.5-.5 1.5-.5-1.5-1.5-.5 1.5-.5zM7.5 5l.4 1.1 1.1.4-1.1.4-.4 1.1-.4-1.1L6 6.5l1.1-.4z"/>',
    "online": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c3 2.6 3.6 5.4 3.6 8.5s-.6 5.9-3.6 8.5c-3-2.6-3.6-5.4-3.6-8.5S9 6.1 12 3.5z"/>',
    "import": '<path d="M12 4v10M8 10.5l4 4 4-4M4.5 15v3.5a1 1 0 0 0 1 1h13a1 1 0 0 0 1-1V15"/>',
    "checks": '<path d="M9 4.5h6v3H9zM9 6H6.5a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h11a1 1 0 0 0 1-1V7a1 1 0 0 0-1-1H15M9 14l2.2 2.2L15.5 12"/>',
    "replace": '<path d="M4 8.5h14M14.5 5 18 8.5 14.5 12M20 15.5H6M9.5 12 6 15.5 9.5 19"/>',
    "compare": '<path d="M4 5.5h6.5v13H4zM13.5 5.5H20v13h-6.5zM6 9h2.5M6 12h2.5M15.5 12H18M15.5 15H18"/>',
    "database": '<ellipse cx="12" cy="6" rx="7" ry="2.7"/><path d="M5 6v12c0 1.5 3.1 2.7 7 2.7s7-1.2 7-2.7V6M5 12c0 1.5 3.1 2.7 7 2.7s7-1.2 7-2.7"/>',
    "settings": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "up": '<path d="m7 14 5-5 5 5"/>',
    "plugin": '<path d="M9 15l6-6M10.5 7.5l2-2a4.2 4.2 0 0 1 6 6l-2 2M13.5 16.5l-2 2a4.2 4.2 0 0 1-6-6l2-2"/>',
}
LOGO = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#2a3d6b"/>
<g transform="translate(-1 1) rotate(45 32 32)"><path d="M23 7h18v6H23zM32 58C29 47 16 41 16 30c0-5 4.5-9 5.5-13.5H32z" fill="#f6edda"/>
<path d="M32 58c3-11 16-17 16-28 0-5-4.5-9-5.5-13.500H32z" fill="#e6b04a"/>
<path d="M32 50V32" stroke="#2a3d6b" stroke-width="3" stroke-linecap="round"/><circle cx="32" cy="30" r="4.4" fill="#2a3d6b"/></g></svg>'''


def _render(svg, side):
    px = QPixmap(side, side)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, side, side))
    p.end()
    return px


def icon(name, colour, off_colour=None):
    def svg(c):
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="C" stroke-width="1.8" '
                'stroke-linecap="round" stroke-linejoin="round">%s</svg>' % _ICONS[name]).replace('"C"', '"%s"' % c)
    i = QIcon(_render(svg(colour), 48))
    if off_colour:
        i.addPixmap(_render(svg(off_colour), 48), QIcon.Mode.Disabled)
    return i


def swatch(colour, off_colour):
    """The square of a colour filter: filled if shown, crossed out if hidden."""
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="5" fill="%s" ' \
          'stroke="%s" stroke-width="2"/>%s</svg>'
    i = QIcon()
    i.addPixmap(_render(svg % (colour, colour, ""), 48), QIcon.Mode.Normal, QIcon.State.On)
    i.addPixmap(_render(svg % ("none", colour, '<path d="m8 8 8 8M16 8l-8 8" stroke="%s" stroke-width="2.4"/>' % off_colour), 48),
                QIcon.Mode.Normal, QIcon.State.Off)
    return i


def logo(side=256):
    return _render(LOGO, side)


def system_theme():
    return LIGHT if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light else DARK


def apply(app, t):
    p, R = QPalette(), QPalette.ColorRole
    for role, c in ((R.Window, "background"), (R.Base, "input"), (R.AlternateBase, "surface"), (R.Button, "surface"),
                    (R.WindowText, "text"), (R.Text, "text"), (R.ButtonText, "text"), (R.ToolTipBase, "surface"),
                    (R.ToolTipText, "text"), (R.PlaceholderText, "muted"), (R.Highlight, "accent"),
                    (R.HighlightedText, "on_accent"), (R.Link, "accent")):
        p.setColor(role, QColor(t[c]))
    for r in (R.WindowText, R.Text, R.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, r, QColor(t["muted"]))
    app.setPalette(p)
    # style sheets accept images only from files
    if not hasattr(app, "icon_folder"):
        app.icon_folder = QTemporaryDir()
    d, files = app.icon_folder.path().replace("\\", "/"), {}
    for name, c in (("down", "muted"), ("check", "on_accent")):
        f = "%s/%s%s.png" % (d, name, t[c][1:])
        if not os.path.exists(f):
            icon(name, t[c]).pixmap(48, 48).save(f)
        files["img_" + name] = f
    s = STYLE % (t | files)
    if t.get("font"):
        s = re.sub(r'font-family: [^;]+;', 'font-family: "%s", "Segoe UI";' % t["font"], s)
    k = t.get("scale", 1)
    app.setStyleSheet(re.sub(r"font-size: (\d+)pt", lambda m: "font-size: %.1fpt" % (int(m[1]) * k), s))


STYLE = """
* { font-family: "Segoe UI Variable Text", "Segoe UI"; font-size: 10pt; }
QMainWindow, QDialog, QMessageBox { background: %(background)s; }
QLabel { background: transparent; }
QLabel#title { font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 15pt; font-weight: 600; }
QLabel#brand { font-weight: 600; color: %(text)s; background: transparent; }
QLabel#banner { font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 34pt; font-weight: 700; }
QLabel#big { font-family: "Segoe UI Variable Display", "Segoe UI"; font-size: 24pt; font-weight: 600; }
QLabel#muted, QLabel#label { color: %(muted)s; }
QLabel#label { font-weight: 600; }
QMenuBar { background: %(background)s; padding: 2px 8px; }
QMenuBar::item { padding: 5px 10px; border-radius: 6px; background: transparent; color: %(muted)s; }
QMenuBar::item:selected { background: %(hover)s; color: %(text)s; }
QMenu { background: %(surface)s; border: 1px solid %(border)s; padding: 6px; }
QMenu::item { padding: 7px 28px 7px 14px; border-radius: 6px; }
QMenu::item:selected { background: %(selected)s; }
QMenu::item:disabled { color: %(muted)s; }
QMenu::separator { height: 1px; background: %(border)s; margin: 5px 8px; }
QToolTip { background: %(surface)s; color: %(text)s; border: 1px solid %(border)s; padding: 6px; }
QPushButton { background: %(surface)s; border: 1px solid %(border)s; border-radius: 8px; padding: 7px 16px; }
QPushButton:hover { background: %(hover)s; border-color: %(muted)s; }
QPushButton:focus { border-color: %(accent)s; }
QPushButton:disabled { color: %(muted)s; }
QPushButton#primary { background: %(accent)s; color: %(on_accent)s; border-color: %(accent)s; font-weight: 600; }
QPushButton#primary:hover { background: %(pressed)s; border-color: %(pressed)s; }
QPushButton#primary:disabled { background: %(border)s; border-color: %(border)s; color: %(muted)s; }
QPushButton#icon { background: transparent; border: 1px solid transparent; padding: 7px; }
QPushButton#icon:hover { background: %(hover)s; }
QPushButton#icon:focus { border-color: %(accent)s; }
QToolButton#tool { background: transparent; border: 1px solid transparent; border-radius: 9px; padding: 5px 9px;
  color: %(text)s; font-size: 9pt; }
QToolButton#tool:hover { background: %(hover)s; border-color: %(border)s; }
QToolButton#tool:focus { border-color: %(accent)s; }
QWidget#notice { background: %(selected)s; border-radius: 8px; }
QFrame#card { background: %(surface)s; border: 1px solid %(border)s; border-radius: 10px; }
QListWidget { background: %(surface)s; border: 1px solid %(border)s; border-radius: 8px; outline: 0; }
QListWidget#list::item { padding: 7px 9px; border-bottom: 1px solid %(border)s; }
QListWidget#list::item:selected { background: %(selected)s; color: %(text)s; }
QTabWidget::pane { border: 0; }
QTabBar::tab { background: transparent; color: %(muted)s; padding: 8px 16px; border-bottom: 2px solid transparent; }
QTabBar::tab:selected { color: %(text)s; border-bottom-color: %(accent)s; }
QTabBar::tab:hover { color: %(text)s; }
QTabBar#mod::tab { padding: 6px 10px; max-width: 210px; }
QTextBrowser { background: %(surface)s; border: 1px solid %(border)s; border-radius: 8px; padding: 8px; }
QRadioButton { spacing: 9px; }
QRadioButton::indicator { width: 17px; height: 17px; border: 1px solid %(muted)s; border-radius: 9px; background: %(input)s; }
QRadioButton::indicator:hover, QRadioButton:focus::indicator { border-color: %(accent)s; }
QRadioButton::indicator:checked { border-color: %(accent)s; background: qradialgradient(cx:.5, cy:.5, radius:.5, fx:.5, fy:.5,
  stop:0 %(on_accent)s, stop:.38 %(on_accent)s, stop:.46 %(accent)s, stop:1 %(accent)s); }
QRadioButton::indicator:disabled { border-color: %(border)s; }
QRadioButton:disabled { color: %(muted)s; }
QPushButton#preview { padding: 6px; border-radius: 10px; }
QPushButton#preview:checked { border: 2px solid %(accent)s; padding: 5px; }
QPushButton#colour { text-align: left; padding: 7px 12px; }
QPushButton#recent { text-align: left; padding: 10px 14px; }
QPushButton#filter { background: transparent; border: 1px solid transparent; border-radius: 13px; padding: 5px 13px;
  color: %(muted)s; }
QPushButton#filter:hover { background: %(hover)s; color: %(text)s; }
QPushButton#filter:checked { background: %(selected)s; color: %(text)s; }
QPushButton#tint { border: 1px solid %(border)s; border-radius: 8px; padding: 5px 9px; color: %(text)s; background: %(surface)s; }
QPushButton#tint:hover { border-color: %(muted)s; }
QPushButton#tint:!checked { background: transparent; border-color: transparent; color: %(muted)s; }
QPushButton#tint:focus { border-color: %(accent)s; }
QHeaderView QLineEdit { border-radius: 5px; padding: 2px 6px; font-weight: 400; }
QPushButton#filter:focus { border-color: %(accent)s; }
QLineEdit, QPlainTextEdit, QComboBox { background: %(input)s; border: 1px solid %(border)s; border-radius: 8px;
  selection-background-color: %(accent)s; selection-color: %(on_accent)s; }
QLineEdit { padding: 8px 10px; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: %(accent)s; }
QPlainTextEdit { padding: 8px; font-size: 12pt; }
QPlainTextEdit[readOnly="true"] { background: %(background)s; }
QComboBox { padding: 7px 12px; }
QComboBox::drop-down { border: 0; width: 30px; }
QComboBox::down-arrow { image: url("%(img_down)s"); width: 18px; height: 18px; }
QCheckBox { spacing: 9px; }
QCheckBox::indicator, QListWidget::indicator, QTableView::indicator { width: 17px; height: 17px; border: 1px solid %(muted)s; border-radius: 5px; background: %(input)s; }
QCheckBox::indicator:hover, QCheckBox:focus::indicator { border-color: %(accent)s; }
QCheckBox::indicator:checked, QListWidget::indicator:checked, QTableView::indicator:checked { background: %(accent)s; border-color: %(accent)s; image: url("%(img_check)s"); }
QCheckBox::indicator:disabled { border-color: %(border)s; }
QCheckBox:disabled { color: %(muted)s; }
QComboBox QAbstractItemView { background: %(surface)s; border: 1px solid %(border)s;
  selection-background-color: %(selected)s; selection-color: %(text)s; outline: 0; }
QTableView { background: %(surface)s; border: 1px solid %(border)s; border-radius: 10px; outline: 0; }
QTableView#small { border-radius: 8px; }
QTableView#small::item { padding: 0 8px; }
QTableView#small::item:selected { background: %(selected)s; color: %(text)s; }
QHeaderView { background: transparent; }
QHeaderView::section { background: %(surface)s; color: %(muted)s; border: 0; border-bottom: 1px solid %(border)s;
  padding: 9px 8px; font-weight: 600; text-align: left; }
QSplitter::handle { background: transparent; }
QSplitter::handle:vertical { height: 10px; }
QSplitter::handle:horizontal { width: 12px; }
QProgressBar { background: %(border)s; border: 0; border-radius: 4px; min-height: 8px; max-height: 8px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 4px; }
QStatusBar { background: %(background)s; color: %(muted)s; }
QStatusBar::item { border: 0; }
QScrollBar { background: transparent; border: 0; }
QScrollBar:vertical { width: 12px; margin: 2px; } QScrollBar:horizontal { height: 12px; margin: 2px; }
QScrollBar::handle { background: %(border)s; border-radius: 4px; }
QScrollBar::handle:vertical { min-height: 36px; } QScrollBar::handle:horizontal { min-width: 36px; }
QScrollBar::handle:hover { background: %(muted)s; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; border: 0;
  width: 0; height: 0; }
"""
