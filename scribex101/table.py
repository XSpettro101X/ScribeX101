"""The row table, the suggestions and the progress bar: models and painting."""
import re

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QHeaderView, QLineEdit, QPushButton, QStyle, QStyledItemDelegate, QWidget

from . import theme
from .helpers import CHECKS
from .language import T
from .row import SUSPECT, TRANSLATED, VALIDATED, origin_name, state_name

COL_STATE, COL_GROUP, COL_FID, COL_EDID, COL_FIELD, COL_ORIGINAL, COL_TRANSLATION, COL_ORIGIN, COL_TICK = range(9)
COLUMNS = ("", "col_group", "ID", "EDID", "col_field", "original", "translation", "col_origin", "")
WIDTHS = (16, 84, 88, 180, 70, 0, 0, 100, 40)  # 0: they share the remaining space
codes_differ = lambda r: CHECKS["chk_tags"](r, None)
# in EET4 order: (name in the theme, text, always shown among the filters)
COLOURS = (("empty", "st_empty", True), ("other", "st_script", False), ("suspect", "st_suspect", False),
           ("pink", "st_own", False), ("lime", "st_loaded", False), ("sky", "st_auto", False), ("magenta", "st_same", False),
           ("blue", "st_web", False), ("yellow", "st_near", False), ("translated", "st_translated", True), ("cyan", "st_twin", False),
           ("validated", "st_validated", True))
_STATE_COLOURS = {SUSPECT: "suspect", 10: "pink", 20: "lime", 50: "sky", 52: "magenta", 70: "blue", 80: "yellow",
                  TRANSLATED: "translated", 98: "cyan", VALIDATED: "validated"}
HIDDEN_BY_DEFAULT = frozenset(["other"])
CELLS = ((COL_GROUP, lambda r: r.rec_type.strip("_")), (COL_FID, lambda r: r.id_text), (COL_EDID, lambda r: r.edid),
         (COL_FIELD, lambda r: r.field),
         (COL_ORIGINAL, lambda r: r.original), (COL_TRANSLATION, lambda r: r.translation),
         (COL_ORIGIN, lambda r: origin_name(r.origin)))
SORT_KEYS = {COL_STATE: lambda r: (r.script, r.state), COL_TICK: lambda r: (r.script, r.state)} | {
    c: lambda r, f=f: f(r).casefold() for c, f in CELLS}


def row_colour(r):
    """The colour of a row. Without a translation it is "empty", whatever its state number."""
    return "other" if r.script else "empty" if not r.translation else _STATE_COLOURS.get(r.state, "translated")


_RTL = re.compile("[\u0590-\u08ff]")
_VCENTER = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignAbsolute


def mark_spaces(s):
    """Spaces that would go unnoticed (outer, double) drawn as ␣."""
    s = one_line(s)
    return re.sub(r"^ +| +$|  +", lambda m: "␣" * len(m.group()), s)


def one_line(s):
    return s[:300].replace("\r\n", " ⏎ ").replace("\n", " ⏎ ")


def row_state_name(r):
    return T("st_script") if r.script else state_name(r.state if r.translation else 0)


class RowModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows, self.visible = [], []
        self.reasons = {}  # {id(row): (reason key, text)}: if set, only these rows are shown

    def set_rows(self, rows, visible):
        self.beginResetModel()
        self.rows, self.visible = rows, visible
        self.endResetModel()

    def rowCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.visible)

    def columnCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(COLUMNS)

    def headerData(self, n, o, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole:
            return (T(COLUMNS[n]) if COLUMNS[n].islower() else COLUMNS[n]) if o == Qt.Orientation.Horizontal else n + 1
        if role == Qt.ItemDataRole.ToolTipRole and o == Qt.Orientation.Horizontal:
            return T("sort_tip")

    def data(self, i, role=Qt.ItemDataRole.DisplayRole):
        r = self.rows[self.visible[i.row()]]
        if role == Qt.ItemDataRole.UserRole:
            return r
        if role == Qt.ItemDataRole.DisplayRole:
            c = i.column()
            return row_state_name(r) if c in (COL_STATE, COL_TICK) else mark_spaces(dict(CELLS)[c](r))
        if role == Qt.ItemDataRole.ToolTipRole:
            if id(r) in self.reasons:
                m, t = self.reasons[id(r)]
                return T(m) + ("\n" + t[:600] if t else "")
            if i.column() == COL_TICK:
                return "" if r.script or not r.translation else T("tick_tip")
            if i.column() in (COL_ORIGINAL, COL_TRANSLATION):
                t = r.original if i.column() == COL_ORIGINAL else r.translation
                return t[:900] if len(t) > 30 or "\n" in t else ""
            return "%s\n%s %s · %s %d%s" % (row_state_name(r), r.rec_type, r.id_text, r.field, r.occ, "\n" + r.info[:400] if r.info else "")

    def refresh(self, rows):
        pending = {id(r) for r in rows}
        for n, v in enumerate(self.visible):
            if id(self.rows[v]) in pending:
                self.dataChanged.emit(self.index(n, 0), self.index(n, len(COLUMNS) - 1))
                pending.discard(id(self.rows[v]))
                if not pending:
                    break


class _TextDelegate(QStyledItemDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.t, self.search_term = theme.DARK, ""

    def points(self, n):
        return n * self.t.get("scale", 1)

    def paint_background(self, p, o):
        if o.state & QStyle.StateFlag.State_Selected:
            p.fillRect(o.rect, QColor(self.t["selected"]))
        elif o.state & QStyle.StateFlag.State_MouseOver:
            p.fillRect(o.rect, QColor(self.t["hover"]))
        p.setPen(QPen(QColor(self.t["border"])))
        p.drawLine(o.rect.bottomLeft(), o.rect.bottomRight())

    def draw_text(self, p, o, r, s, colour, f, at_end=False, elide=Qt.TextElideMode.ElideRight):
        """The text starts on the side of the interface language but flows in the direction of its own."""
        rtl = (o.direction == Qt.LayoutDirection.RightToLeft) != at_end
        p.setFont(f)
        m, k = QFontMetrics(f), s.casefold().find(self.search_term) if self.search_term else -1
        if k > 20 and m.horizontalAdvance(s[:k + len(self.search_term)]) > r.width() - 20:
            s = "…" + s[k - 12:]  # the search term would be outside the cell
            k = 13
        if k >= 0 and not rtl and not _RTL.search(s):
            x = r.left() + m.horizontalAdvance(s[:k])
            width = min(m.horizontalAdvance(s[k:k + len(self.search_term)]), r.right() - x)
            if width > 0:
                highlight = QColor(self.t["accent"])
                highlight.setAlpha(90)
                p.fillRect(QRectF(x, r.center().y() - m.height() / 2, width, m.height()), highlight)
        p.setPen(QColor(colour))
        p.setLayoutDirection(Qt.LayoutDirection.LayoutDirectionAuto)
        p.drawText(r, _VCENTER | (Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft),
                   QFontMetrics(f).elidedText(s, elide, int(r.width())))


class RowDelegate(_TextDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.search_terms = {}  # column: text to highlight
        self.tick_icons = {}

    def paint(self, p, o, i):
        r, c, t, q = i.data(Qt.ItemDataRole.UserRole), i.column(), self.t, o.rect
        colour, is_selected = row_colour(r), bool(o.state & QStyle.StateFlag.State_Selected)
        p.save()
        p.fillRect(q, QColor(t["selected"] if is_selected else t.get("tints", {}).get(colour, t["surface"])))
        if c == COL_STATE:
            p.fillRect(q, QColor(t.get(colour, t["other"])))
        p.setPen(QPen(QColor(t["accent"] if is_selected else t["border"])))
        p.drawLine(q.bottomLeft(), q.bottomRight())
        if is_selected:
            p.drawLine(q.topLeft(), q.topRight())
        elif c not in (COL_STATE, COL_TICK):
            x = q.left() if o.direction == Qt.LayoutDirection.RightToLeft else q.right()
            p.drawLine(x, q.top(), x, q.bottom())
        if c == COL_TICK:
            if r.translation and not r.script and (px := self.tick_icons.get(r.state == VALIDATED)):
                n = min(20, q.height() - 4)
                px.paint(p, q.center().x() - n // 2 + 1, q.center().y() - n // 2 + 1, n, n)
        elif c != COL_STATE:
            f = QFont(o.font)
            if c not in (COL_ORIGINAL, COL_TRANSLATION):
                f.setPointSizeF(self.points(9))
            self.search_term = self.search_terms.get(c, "")
            self.draw_text(p, o, q.adjusted(8, 0, -6, 0), i.data(), t["text"], f)
        p.restore()


class GroupDelegate(_TextDelegate):
    """A group: code, name, and how many rows are validated out of the total."""

    def sizeHint(self, o, i):
        return QSize(100, round(self.points(25)))

    def paint(self, p, o, i):
        code, name, count = i.data(Qt.ItemDataRole.UserRole + 1)
        p.save()
        self.paint_background(p, o)
        d, f = o.rect.adjusted(9, 0, -9, 0), QFont(o.font)
        f.setPointSizeF(self.points(9))
        m, rtl = QFontMetrics(f), o.direction == Qt.LayoutDirection.RightToLeft
        self.draw_text(p, o, d, count, self.t["muted"], f, at_end=True)
        n = m.horizontalAdvance(count) + 8
        d = d.adjusted(n, 0, 0, 0) if rtl else d.adjusted(0, 0, -n, 0)
        self.draw_text(p, o, d, code, self.t["text"], f)
        n = (max(m.horizontalAdvance(code), self.points(40)) if name else 0) + 8
        self.draw_text(p, o, d.adjusted(0, 0, -n, 0) if rtl else d.adjusted(n, 0, 0, 0), name, self.t["muted"], f)
        p.restore()


class FilterHeader(QHeaderView):
    """Column titles, each with a filter box above it."""
    filters_changed = Signal()

    def __init__(self, parent):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.filter_boxes = {}
        for c, _ in CELLS:
            w = self.filter_boxes[c] = QLineEdit(self)
            w.textChanged.connect(lambda _: self.filters_changed.emit())
        self.clear_button = QPushButton(self, objectName="icon")
        self.clear_button.setStyleSheet("padding: 0")
        self.sectionResized.connect(lambda *_: self.place_boxes())
        parent.horizontalScrollBar().valueChanged.connect(lambda _: self.place_boxes())

    def box_height(self):
        return self.fontMetrics().height() + 12

    def sizeHint(self):
        s = super().sizeHint()
        s.setHeight(s.height() + self.box_height() + 6)
        return s

    def updateGeometries(self):
        self.setViewportMargins(0, self.box_height() + 6, 0, 0)
        super().updateGeometries()
        self.place_boxes()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.place_boxes()

    def place_boxes(self):
        for c, w in (*self.filter_boxes.items(), (COL_TICK, self.clear_button)):
            w.setGeometry(self.sectionViewportPosition(c) + 2, 5, max(0, self.sectionSize(c) - 4), self.box_height())

    def filter_texts(self):
        return {c: w.text().strip() for c, w in self.filter_boxes.items() if w.text().strip()}


class SuggestionDelegate(_TextDelegate):
    """A suggestion: translation above, origin below, shortcut at the end."""

    def sizeHint(self, o, i):
        return QSize(100, round(self.points(48)))

    def paint(self, p, o, i):
        c, t = i.data(Qt.ItemDataRole.UserRole), self.t
        p.save()
        self.paint_background(p, o)
        d = o.rect.adjusted(11, 5, -11, -5)
        top, bottom = d.adjusted(0, 0, 0, -d.height() // 2), d.adjusted(0, d.height() // 2, 0, 0)
        f, small = QFont(o.font), QFont(o.font)
        small.setPointSizeF(self.points(8.5))
        if i.row() < 9:
            shortcut = "Ctrl+%d" % (i.row() + 1)
            self.draw_text(p, o, top, shortcut, t["muted"], small, at_end=True)
            n = QFontMetrics(small).horizontalAdvance(shortcut) + 10
            top = top.adjusted(n, 0, 0, 0) if o.direction == Qt.LayoutDirection.RightToLeft else top.adjusted(0, 0, -n, 0)
        self.draw_text(p, o, top, one_line(c["text"]), t["text"], f)
        self.draw_text(p, o, bottom, c["source"], t["accent" if c["exact"] else "muted"], small)
        p.restore()


class ProgressBar(QWidget):
    """Two-level bar: how much is translated and, within it, validated."""

    def __init__(self):
        super().__init__()
        self.t, self.translated, self.validated = theme.DARK, 0.0, 0.0
        self.setFixedHeight(6)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
            p.translate(self.width(), 0)
            p.scale(-1, 1)
        for share, c in ((1, "border"), (self.translated, "translated"), (self.validated, "validated")):
            if share > 0:
                p.setBrush(QColor(self.t[c]))
                p.drawRoundedRect(QRectF(0, 0, max(6, self.width() * share), 6), 3, 3)
        p.end()
