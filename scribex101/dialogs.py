"""The tool dialogs."""
import os
import re
import subprocess
from collections import Counter

from PySide6.QtCore import QAbstractTableModel, QBuffer, QIODevice, QLocale, QModelIndex, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import QAbstractItemView, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, \
    QFileDialog, QFontComboBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, \
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QScrollArea, QSlider, QTableView, \
    QTableWidget, QTableWidgetItem, QTabWidget, QTextBrowser, QVBoxLayout, QWidget

from . import assistant, language, theme, web
from .helpers import CHECKS, compile_rule, eet4_rules, fix_slips, inconsistent_names, match_edges, run_checks, what_changed
from .language import T
from .row import TRANSLATED

YES = QMessageBox.StandardButton.Yes


def format_number(n):
    return QLocale(language.QT_LOCALES.get(language.current, language.current)).toString(int(n))


def make_label(text, name="", width=0):
    w = QLabel(text)
    w.setObjectName(name)
    w.setWordWrap(True)
    if width:
        w.setMinimumWidth(width)
    return w


class ToolDialog(QDialog):
    """Title, explanation, content (self.v) and buttons at the bottom."""

    def __init__(self, window, title, text="", width=520, ok_text="", close_key="cancel"):
        super().__init__(window, windowTitle=title)
        self.f = window
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 16)
        outer.setSpacing(12)
        if text:
            outer.addWidget(make_label(text, "muted"))
        self.v = QVBoxLayout()
        self.v.setSpacing(10)
        outer.addLayout(self.v, 1)
        self.button_box = QDialogButtonBox()
        self.button_box.addButton(T(close_key), QDialogButtonBox.ButtonRole.RejectRole).setAutoDefault(False)
        self.ok_button = None
        if ok_text:
            self.ok_button = self.button_box.addButton(ok_text, QDialogButtonBox.ButtonRole.AcceptRole)
            self.ok_button.setObjectName("primary")
            self.ok_button.setDefault(True)
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        outer.addWidget(self.button_box)
        self.setMinimumWidth(width)

    def button(self, text, f, help_text="", name=""):
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.setObjectName(name)
        b.setToolTip(help_text)
        b.clicked.connect(lambda _=False: f())
        return b


# ---- saving
class SaveFormatDialog(ToolDialog):
    def __init__(self, f):
        super().__init__(f, T("save"), T("sv_ask"), 480, T("save"))
        current = os.path.splitext(f.project.path)[1].lower()
        self.eet = QRadioButton(".eet  ·  EET4, ScribeX101", checked=current != ".sst")
        self.sst = QRadioButton(".sst  ·  xTranslator", checked=current == ".sst")
        self.always = QCheckBox(T("sv_always"))
        for w, note in ((self.eet, "sv_eet"), (self.sst, "sv_sst_copy" if current == ".eet" else "sst_no_validated")):
            self.v.addWidget(w)
            h = QHBoxLayout()
            h.setContentsMargins(26, 0, 0, 4)
            h.addWidget(make_label(T(note), "muted"))
            self.v.addLayout(h)
        self.v.addWidget(self.always)

    def extension(self):
        return ".sst" if self.sst.isChecked() else ".eet"


# ---- settings
class SettingsDialog(ToolDialog):
    def __init__(self, f):
        super().__init__(f, T("settings").rstrip("…"), width=460, close_key="close")
        g = QFormLayout()
        g.setSpacing(12)
        self.v.addLayout(g)

        def choice(title, entries, current, on_change):
            c = QComboBox()
            for k, n in entries:
                c.addItem(n, k)
            c.setCurrentIndex(max(0, c.findData(current)))
            c.currentIndexChanged.connect(lambda _: on_change(c.currentData()))
            l = QLabel(T(title))
            l.setBuddy(c)
            g.addRow(l, c)
            return c
        # on a language change this dialog is reopened, already translated
        choice("ui_language", language.UI_LANGUAGES.items(), language.current, lambda x: (f.set_ui_language(x), self.done(2)))
        g.addRow(T("theme"), self.button(T("ap_title") + "…", lambda: AppearanceDialog(f, self).exec()))
        entries = [(k, v[0]) for k, v in language.MOD_LANGUAGES.items()]
        choice("from_language", entries, f.languages[0], lambda x: (f.set_languages(x, None), self._update_note()))
        self.target_box = choice("to_language", entries, f.languages[1], self._target_changed)
        self.note_label = make_label("", "muted")
        self.v.addWidget(self.note_label)
        c = QCheckBox(T("identical_auto"), checked=f.option("group_identical", True))
        c.setToolTip(T("identical_auto_tip"))
        c.toggled.connect(lambda x: f.pref.setValue("group_identical", x))
        self.v.addWidget(c)
        c = QCheckBox(T("fill_option"), checked=f.option("fill", True))
        c.setToolTip(T("fill_option_tip"))
        c.toggled.connect(lambda x: (f.pref.setValue("fill", x), f.show_fill()))
        self.v.addWidget(c)
        c = QCheckBox(T("new_check"), checked=f.option("check_updates", True))
        c.setToolTip(T("new_check_tip"))
        c.toggled.connect(lambda x: f.pref.setValue("check_updates", x))
        self.v.addWidget(c)
        self._update_note()

    def _target_changed(self, x):
        self.f.set_languages(None, x)
        self.target_box.blockSignals(True)  # if the answer was no, the choice goes back
        self.target_box.setCurrentIndex(self.target_box.findData(self.f.languages[1]))
        self.target_box.blockSignals(False)
        self._update_note()

    def _update_note(self):
        self.note_label.setText(T("settings_note") + (
            " " + T("fonts") if language.MOD_LANGUAGES[self.f.languages[1]][1] != "cp1252" else ""))


class AppearanceDialog(ToolDialog):
    """Theme, colours, font and sizes, each applied at once to the program behind."""
    KEYS = ("theme", "font", "text_size", "row_height", "tool_labels", "suggestions_panel", "origin_column")

    def __init__(self, f, parent=None):
        super().__init__(f, T("ap_title"), T("ap_text"), 560, close_key="close")
        if parent:
            self.setParent(parent, self.windowFlags())
        p, v = f.pref, self.v
        g = QGridLayout()
        g.setSpacing(8)
        v.addLayout(g)
        self.theme_group = QButtonGroup(self)
        self.theme_names = ("system", *theme.THEMES)
        for n, k in enumerate(self.theme_names):
            b = self.button("", lambda k=k: self._set_theme(k), name="preview")
            b.setCheckable(True)
            b.setIcon(QIcon(theme.preview(k)))
            b.setIconSize(QSize(92, 56))
            name = T(("theme_" if k in ("system", "light", "dark") else "th_") + k)
            b.setToolTip(name)
            b.setAccessibleName(name)
            self.theme_group.addButton(b, n)
            q = QVBoxLayout()
            q.setSpacing(3)
            q.addWidget(b, 0, Qt.AlignmentFlag.AlignHCenter)
            e = make_label(name, "muted")
            e.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            q.addWidget(e)
            g.addLayout(q, n // 4, n % 4)

        v.addWidget(make_label(T("ap_colours"), "label"))
        g = QGridLayout()
        g.setSpacing(6)
        v.addLayout(g)
        self.colour_buttons = {}
        for n, (k, t) in enumerate((("background", "ap_background"), ("accent", "ap_accent"), ("empty", "st_empty"),
                                    ("translated", "st_translated"), ("validated", "st_validated"), ("suspect", "st_suspect"))):
            b = self.colour_buttons[k] = self.button("  " + T(t), lambda k=k, t=t: self._pick_colour(k, t), T("ap_colours_tip"), "colour")
            g.addWidget(b, n // 3, n % 3)
        v.addWidget(self.button(T("ap_blind"), self._set_colour_blind), 0, Qt.AlignmentFlag.AlignLeft)

        g = QFormLayout()
        g.setSpacing(10)
        v.addLayout(g)
        self.font_box = QFontComboBox()
        self.font_box.setEditable(False)
        self.font_box.setCurrentFont(QFont(p.value("font") or "Segoe UI"))
        self.font_box.currentFontChanged.connect(lambda x: self._set("font", x.family()))
        g.addRow(T("ap_font"), self.font_box)
        h = QHBoxLayout()
        self.size_slider = QSlider(Qt.Orientation.Horizontal, minimum=8, maximum=16, value=round(int(p.value("text_size") or 100) / 10))
        self.size_slider.setAccessibleName(T("ap_size"))
        self.size_label = QLabel()
        self.size_slider.valueChanged.connect(lambda x: self._set("text_size", x * 10))
        h.addWidget(self.size_slider, 1)
        h.addWidget(self.size_label)
        g.addRow(T("ap_size"), h)
        self.row_height_box = QComboBox()
        for k in theme.ROW_HEIGHTS:
            self.row_height_box.addItem(T("ap_" + k), k)
        self.row_height_box.setCurrentIndex(self.row_height_box.findData(p.value("row_height") or "normal"))
        self.row_height_box.currentIndexChanged.connect(lambda _: self._set("row_height", self.row_height_box.currentData()))
        g.addRow(T("ap_rows"), self.row_height_box)
        self.check_boxes = []
        for k, t in (("tool_labels", "ap_names"), ("suggestions_panel", "ap_suggestions"), ("origin_column", "ap_origin")):
            c = QCheckBox(T(t), checked=f.option(k, True))
            c.toggled.connect(lambda x, k=k: self._set(k, x))
            v.addWidget(c)
            self.check_boxes.append(c)
        b = self.button_box.addButton(T("ap_reset"), QDialogButtonBox.ButtonRole.ResetRole)
        b.setAutoDefault(False)  # Enter must not reset everything
        b.clicked.connect(lambda _=False: self._reset())
        self._refresh()
        self.theme_group.checkedButton().setFocus()

    def _refresh(self):
        t = self.f.t
        self.theme_group.button(self.theme_names.index(self.f.pref.value("theme") or "system")
                                if (self.f.pref.value("theme") or "system") in self.theme_names else 0).setChecked(True)
        for k, b in self.colour_buttons.items():
            x = QPixmap(32, 32)
            x.fill(QColor(t[k]))
            b.setIcon(QIcon(x))
        self.size_label.setText("%s%%" % format_number(self.size_slider.value() * 10))

    def _set(self, k, x):
        self.f.pref.setValue(k, x)
        self.f.apply_theme()
        self._refresh()

    def _clear_colours(self):
        for k in self.colour_buttons:
            self.f.pref.remove("colour_" + k)

    def _set_theme(self, k):
        self._clear_colours()
        self._set("theme", k)

    def _pick_colour(self, k, t):
        c = QColorDialog.getColor(QColor(self.f.t[k]), self, T(t))
        if c.isValid():
            self._set("colour_" + k, c.name())

    def _set_colour_blind(self):
        for k, c in theme.COLOUR_BLIND.items():
            self.f.pref.setValue("colour_" + k, c)
        self.f.apply_theme()
        self._refresh()

    def _reset(self):
        self._clear_colours()
        for k in self.KEYS:
            self.f.pref.remove(k)
        for w in (self.font_box, self.size_slider, self.row_height_box, *self.check_boxes):
            w.blockSignals(True)
        self.font_box.setCurrentFont(QFont("Segoe UI"))
        self.size_slider.setValue(10)
        self.row_height_box.setCurrentIndex(self.row_height_box.findData("normal"))
        for c in self.check_boxes:
            c.setChecked(True)
        for w in (self.font_box, self.size_slider, self.row_height_box, *self.check_boxes):
            w.blockSignals(False)
        self.f.apply_theme()
        self._refresh()


class GuideDialog(ToolDialog):
    def __init__(self, f):
        super().__init__(f, T("guide"), width=640, close_key="close")
        t = QTextBrowser()
        t.setHtml("".join(T("guide_" + x) + ("<p>%s</p>" % T("colour_tip") if x == "states" else "")
                          for x in ("text", "states", "eet", "xt")))
        t.setMinimumHeight(460)
        self.v.addWidget(t)


# ---- Claude and ChatGPT
class AssistantsDialog(ToolDialog):
    TUNNEL_GUIDE = "https://developers.openai.com/api/docs/guides/secure-mcp-tunnels"

    def __init__(self, f):
        super().__init__(f, T("mcp_menu").rstrip("…"), T("mcp_text"), 620, close_key="close")
        self.allow_box = QCheckBox(T("mcp_on"), checked=f.assistant.enabled)
        self.allow_box.toggled.connect(self._allow)
        self.v.addWidget(self.allow_box)
        self.buttons = {}
        self._add_program(T("mcp_desk"), T("mcp_desk_d"), [self.button(T("mcp_connect"), self._desktop)])
        for k, name, d in (("code", "Claude Code", "mcp_code_d"), ("codex", T("mcp_gpt"), "mcp_gpt_d")):
            self.buttons[k] = self.button("", lambda k=k, name=name: self._connect(k, name))
            self._add_program(name, T(d), [self.buttons[k]])
        self._add_program(T("mcp_web"), T("mcp_web_d"), [
            self.button(T("mcp_guide"), lambda: QDesktopServices.openUrl(QUrl(self.TUNNEL_GUIDE))),
            self.button(T("mcp_copy"), self._copy_tunnel)])
        self.result_label = make_label("")
        self.result_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.v.addWidget(self.result_label)
        self._update_buttons()

    def _add_program(self, name, text, buttons):
        q = QFrame()
        q.setObjectName("card")
        h = QHBoxLayout(q)
        h.setContentsMargins(14, 10, 10, 10)
        t = QVBoxLayout()
        t.setSpacing(2)
        t.addWidget(QLabel("<b>%s</b>" % name))
        t.addWidget(make_label(text, "muted"))
        h.addLayout(t, 1)
        for b in buttons:
            h.addWidget(b)
        self.v.addWidget(q)

    def _update_buttons(self):
        for k, b in self.buttons.items():
            b.setText(T("mcp_disconnect" if assistant.is_connected(k) else "mcp_connect"))

    def _allow(self, on):
        try:
            self.f.assistant.enable(on)
        except OSError as e:
            self.result_label.setText(str(e))

    def _connect(self, k, name):
        on = not assistant.is_connected(k)
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            (assistant.connect_code if k == "code" else assistant.connect_codex)(on)
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            self.result_label.setText(str(e))
            return
        finally:
            QGuiApplication.restoreOverrideCursor()
        if on:
            self.allow_box.setChecked(True)
        self.result_label.setText(T("mcp_done" if on else "mcp_off_done", app=name))
        self._update_buttons()

    def _desktop(self):
        f = os.path.join(assistant.mcp.DATA, "ScribeX101.mcpb")
        try:
            b = QBuffer()
            b.open(QIODevice.OpenModeFlag.WriteOnly)
            theme.logo(512).save(b, "PNG")
            assistant.build_claude_extension(f, bytes(b.data()))
            self.allow_box.setChecked(True)
            os.startfile(f)
            self.result_label.setText(T("mcp_desk_done"))
        except OSError:  # Claude is not installed, or its Store package does not open .mcpb files
            self.result_label.setText(T("mcp_desk_none", file=f))
            if os.path.isfile(f):
                subprocess.Popen('explorer.exe /select,"%s"' % os.path.normpath(f))

    def _copy_tunnel(self):
        QGuiApplication.clipboard().setText(assistant.tunnel_command())
        self.allow_box.setChecked(True)
        self.result_label.setText(T("mcp_copied"))


# ---- automatic filling
class FillDialog(ToolDialog):
    def __init__(self, f, selected_only=False):
        super().__init__(f, T("a_title"), T("t_auto_tip"), ok_text=T("a_go"))
        p, v = f.project, self.v
        self.empty = [r for r in f.visible_rows() if not r.script and not r.translation]
        self.selected = [r for r in f.selected_rows() if not r.script]
        v.addWidget(make_label(T("a_scope"), "label"))
        self.empty_radio = QRadioButton(T("a_empty", n=format_number(len(self.empty))), checked=True)
        self.selected_radio = QRadioButton(T("a_selected", n=format_number(len(self.selected))), enabled=bool(self.selected))
        self.only_empty = _add_scope_choice(self, self.empty_radio, self.selected_radio, self.selected, selected_only or not self.empty, v)
        v.addSpacing(6)

        def add_box(text, name, current, help_text=""):
            c = QCheckBox(text, checked=f.option("auto_" + name, current))
            c.setToolTip(help_text)
            c.toggled.connect(lambda x: f.pref.setValue("auto_" + name, x))
            v.addWidget(c)
            return c
        self.identical_box = add_box(T("a_same"), "identical", True)
        h = QHBoxLayout()
        self.databases_label = make_label("")
        h.addWidget(self.databases_label, 1)
        h.addWidget(self.button(T("t_db") + "…", self._open_databases))
        v.addLayout(h)
        self.numbers_box = add_box(T("a_numbers"), "numbers", True, T("a_numbers_tip"))
        self.punctuation_box = add_box(T("a_punct"), "punctuation", True, T("a_punct_tip"))
        self.patterns_box = add_box(T("a_patterns"), "patterns", True, T("a_patterns_tip"))
        self.other_games_box = add_box(T("a_others"), "other_games", False)
        h = QHBoxLayout()
        self.rules_box = QCheckBox(checked=f.option("auto_rules", True))
        self.rules_box.toggled.connect(lambda x: f.pref.setValue("auto_rules", x))
        h.addWidget(self.rules_box, 1)
        h.addWidget(self.button(T("a_rules_edit"), self._open_rules))
        v.addLayout(h)
        self.other_games_box.toggled.connect(lambda _: self._update())
        self._update()

    def _update(self):
        v = self.f.databases_for_filling()
        self.databases_label.setText(T("a_db", names=", ".join(map(self.f.database_name, v))) if v else T("a_nodb"))
        self.rules_box.setText(T("a_rules", n=len(self.f.rules())))

    def _open_databases(self):
        self.f.database(parent=self)
        self._update()

    def _open_rules(self):
        RulesDialog(self.f, self).exec()
        self._update()

    def accept(self):
        super().accept()
        f = self.f
        rows = _in_scope(self.selected, self.only_empty) if self.selected_radio.isChecked() else self.empty

        def finished(changed):
            n = len(changed)
            if not n:
                QMessageBox.information(f, T("a_title"), T("a_none"))
                return
            by_source = Counter(x for _, x in changed)
            QMessageBox.information(f, T("a_title"), "%s\n\n%s\n\n%s" % (
                T("a_done", n=format_number(n)), "\n".join("%s: %s" % (k, format_number(q)) for k, q in by_source.most_common()),
                T("a_review")))
            f.show_only({id(r): ("a_from", x) for r, x in changed}, T("a_banner", n=format_number(n)))
        f.fill_rows(rows, finished)


def _add_scope_choice(d, a, b, selected, prefer_b, v):
    """Two exclusive buttons, "empty" and "selected", and below them the tick for only the empty ones among the selected."""
    d.scope_group = g = QButtonGroup(d)
    g.addButton(a)
    g.addButton(b)
    (b if selected and (prefer_b or len(selected) > 1) else a).setChecked(True)
    c = QCheckBox(T("a_only_empty"), checked=any(not r.translation for r in selected))
    c.setEnabled(b.isChecked())
    b.toggled.connect(c.setEnabled)
    v.addWidget(a)
    v.addWidget(b)
    h = QHBoxLayout()
    h.setContentsMargins(26, 0, 0, 0)
    h.addWidget(c)
    v.addLayout(h)
    return c


def _in_scope(selected, only_empty):
    return [r for r in selected if not r.translation] if only_empty.isChecked() else selected


_FRENCH = re.compile(r"\b(?:du|des|pour|avec|aux|et|une|sur|dans)\b|\bd['’]|[éèêç]", re.I)


class _PairsDialog(ToolDialog):
    """A table of pairs typed by hand: original and translation."""
    CHECKABLE = False  # true if each pair can be turned off

    def __init__(self, f, parent, title, text, columns, entries):
        super().__init__(f, title, text, 620, close_key="close")
        if parent:
            self.setParent(parent, self.windowFlags())
        t = self.t = QTableWidget(0, 2)
        t.setObjectName("small")
        t.setHorizontalHeaderLabels(columns)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t.verticalHeader().hide()
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setMinimumHeight(240)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for v in entries:
            self._add_pair(*v)
        self.v.addWidget(t)
        self.button_row = QHBoxLayout()
        self.button_row.addWidget(self.button(T("add"), self._new_pair))
        self.button_row.addWidget(self.button(T("remove"), self._remove))
        self.button_row.addStretch(1)
        self.v.addLayout(self.button_row)

    def _add_pair(self, o="", t="", enabled=True):
        n = self.t.rowCount()
        self.t.insertRow(n)
        a = QTableWidgetItem(o)
        if self.CHECKABLE:
            a.setFlags(a.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            a.setCheckState(Qt.CheckState.Checked if enabled else Qt.CheckState.Unchecked)
        self.t.setItem(n, 0, a)
        self.t.setItem(n, 1, QTableWidgetItem(t))

    def _new_pair(self):
        self._add_pair()
        self._edit_cell(self.t.rowCount() - 1, 0)

    def _edit_cell(self, n, c):
        self.t.setCurrentCell(n, c)
        self.t.editItem(self.t.item(n, c))

    def _remove(self):
        for n in sorted({i.row() for i in self.t.selectedIndexes()}, reverse=True):
            self.t.removeRow(n)

    def text(self, n, c):
        return self.t.item(n, c).text() if self.t.item(n, c) else ""


class GlossaryDialog(_PairsDialog):
    """new: (original, translation) to add at once."""

    def __init__(self, f, new=None, parent=None):
        super().__init__(f, parent, T("gl_menu").rstrip("…"), T("gl_text"), [T("original"), T("gl_translation")],
                         f.project.glossary.entries)
        if new and new[0]:
            n = next((n for n in range(self.t.rowCount()) if self.text(n, 0) == new[0]), None)
            if n is None:
                self._add_pair(*new)
                n = self.t.rowCount() - 1
            QTimer.singleShot(0, self, lambda: self._edit_cell(n, 1))
        elif new:
            QTimer.singleShot(0, self, self._new_pair)

    def done(self, x):
        self.t.setCurrentCell(-1, -1)  # closes the cell being edited
        self.f.save_glossary([(self.text(n, 0), self.text(n, 1)) for n in range(self.t.rowCount())])
        super().done(x)


class RulesDialog(_PairsDialog):
    CHECKABLE = True

    def __init__(self, f, parent=None):
        super().__init__(f, parent, T("r_title"), T("r_text"), [T("r_original"), T("r_translation")], f.all_rules())
        self.problems_label = make_label("", "muted")
        self.v.insertWidget(1, self.problems_label)
        self.button_row.addWidget(self.button(T("r_import"), self._import, T("r_import_tip")))
        self.t.itemChanged.connect(lambda _: self._check())
        self._check()

    def _remove(self):
        super()._remove()
        self._check()

    def read(self):
        text = self.text
        return [(text(n, 0), text(n, 1), self.t.item(n, 0).checkState() == Qt.CheckState.Checked)
                for n in range(self.t.rowCount()) if text(n, 0) or text(n, 1)]

    def _check(self):
        bad = 0
        self.t.blockSignals(True)
        for n in range(self.t.rowCount()):
            o, t = (self.t.item(n, c).text() if self.t.item(n, c) else "" for c in (0, 1))
            is_broken = False
            if o or t:
                try:
                    compile_rule(o, t)
                except ValueError:
                    bad, is_broken = bad + 1, True
            for c in (0, 1):
                if self.t.item(n, c):
                    self.t.item(n, c).setForeground(QColor(self.f.t["suspect" if is_broken else "text"]))
        self.t.blockSignals(False)
        self.problems_label.setText(T("r_bad", n=bad) if bad else "")

    def _import(self):
        fs = QFileDialog.getOpenFileNames(self, T("r_import"), self.f.pref.value("eet4_folder", ""), "EET4 (*.xml)")[0]
        if not fs:
            return
        self.f.pref.setValue("eet4_folder", os.path.dirname(fs[0]))
        known = {(o, t) for o, t, _ in self.read()}
        for x in fs:
            try:
                new_rules = [r for r in eet4_rules(x) if r[:2] not in known]
                # those shipped with EET4 translate into French: add them disabled
                is_french = self.f.languages[1] != "fr" and sum(bool(_FRENCH.search(t)) for _, t, _ in new_rules) * 8 > len(new_rules)
                for o, t, a in new_rules:
                    if (o, t) not in known:
                        known.add((o, t))
                        self._add_pair(o, t, a and not is_french)
                if is_french:
                    QMessageBox.information(self, T("r_title"), T("r_french", n=format_number(len(new_rules))))
            except (OSError, SyntaxError):  # ET.ParseError is a SyntaxError
                QMessageBox.warning(self, T("r_title"), "%s\n%s" % (os.path.basename(x), T("e_damaged")))
        self._check()

    def done(self, x):
        self.t.setCurrentCell(-1, -1)  # closes the cell being edited
        self.f.save_rules(self.read())
        super().done(x)


# ---- databases
class _EntriesModel(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.databases, self.v = [], []

    def set_databases(self, databases, text="", names=str):
        """The entries of one or more databases, each with its own; names(database) is the text shown for it."""
        self.beginResetModel()
        self.databases, self.names = databases, names
        self.v = [[*x, a] for a in databases for x in a.search(text)]
        self.endResetModel()

    def rowCount(self, p=QModelIndex()):
        return 0 if p.isValid() else len(self.v)

    def columnCount(self, p=QModelIndex()):
        return 0 if p.isValid() else 2 + (len(self.databases) > 1)

    def headerData(self, n, o, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and o == Qt.Orientation.Horizontal:
            return T(("original", "translation", "t_db")[n])

    def data(self, i, role=Qt.ItemDataRole.DisplayRole):
        if i.column() == 2:
            return self.names(self.v[i.row()][-1]) if role == Qt.ItemDataRole.DisplayRole else None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            s = self.v[i.row()][i.column() + 1]
            return s if role == Qt.ItemDataRole.EditRole else s[:300].replace("\r", "").replace("\n", " ⏎ ")
        if role == Qt.ItemDataRole.ToolTipRole:
            return (T("d_edit_tip") + "\n\n" if i.column() else "") + self.v[i.row()][i.column() + 1][:800]

    def flags(self, i):
        return super().flags(i) | (Qt.ItemFlag.ItemIsEditable if i.column() == 1 else Qt.ItemFlag.NoItemFlags)

    def setData(self, i, s, role=Qt.ItemDataRole.EditRole):
        x = self.v[i.row()]
        if not s.strip() or s == x[2].replace("\r\n", "\n"):
            return False
        x[2] = s.replace("\r\n", "\n").replace("\n", "\r\n") if "\r\n" in x[1] else s
        x[-1].edit(x[0], x[2])
        self.dataChanged.emit(i, i)
        return True


class DatabasesDialog(ToolDialog):
    def __init__(self, f, search="", parent=None):
        super().__init__(f, T("d_title"), T("d_text"), 880, close_key="close")
        if parent:
            self.setParent(parent, self.windowFlags())
        self.e = f.databases
        h = QHBoxLayout()
        h.setSpacing(14)
        self.v.addLayout(h, 1)
        left, right = QVBoxLayout(), QVBoxLayout()
        h.addLayout(left, 2)
        h.addLayout(right, 3)
        self.list_box = QListWidget()
        self.list_box.setObjectName("list")
        self.list_box.setToolTip(T("d_onoff"))
        self.list_box.setMinimumSize(320, 300)
        self.empty_label = make_label(T("d_empty"), "muted")
        left.addWidget(self.empty_label)
        left.addWidget(self.list_box, 1)
        g = QGridLayout()
        g.setSpacing(6)
        add_button = self.button(T("d_add"), self._add, T("d_text"), "primary")
        self.buttons = [self.button(T(k), x) for k, x in (("d_export", self._export), ("remove", self._remove),
                                                         ("d_up", lambda: self._move(-1)), ("d_down", lambda: self._move(1)))]
        for n, b in enumerate((add_button, self.button(T("d_new"), self._new_database), *self.buttons)):
            g.addWidget(b, n // 2, n % 2)
        left.addLayout(g)
        left.addWidget(make_label(T("d_langs", a=f.language_pair()), "muted"))
        self.search_box = QLineEdit(search, placeholderText=T("d_search"), clearButtonEnabled=True)
        self.search_box.textChanged.connect(lambda _: self._refresh())
        right.addWidget(self.search_box)
        self.entries = _EntriesModel()
        t = self.t = QTableView()
        t.setObjectName("small")
        t.setModel(self.entries)
        t.verticalHeader().hide()
        t.setShowGrid(False)
        t.setWordWrap(False)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        right.addWidget(t, 1)
        self.remove_button = self.button(T("d_delete_rows"), self._remove_entries)
        right.addWidget(self.remove_button, 0, Qt.AlignmentFlag.AlignLeft)
        c = QCheckBox(T("d_auto"), checked=f.option("learn", False))
        c.setToolTip(T("d_auto"))
        c.toggled.connect(lambda x: f.pref.setValue("learn", x))
        self.v.addWidget(c)
        self.list_box.currentRowChanged.connect(lambda _: self._refresh())
        self.list_box.itemChanged.connect(self._toggle)
        self._fill_list()
        if search:
            self.search_box.setFocus()

    def _fill_list(self, chosen=None):
        self.list_box.blockSignals(True)
        self.list_box.clear()
        self.offset = int(len(self.e.all) > 1)  # with several databases, the first item searches them all
        if self.offset:
            self.list_box.addItem(QListWidgetItem(T("d_all")))
        for a in self.e.all:
            v = a.entry
            x = QListWidgetItem("\n".join(z for z in (self.f.database_name(a), "%s · %s → %s" % (
                T("d_count", n=format_number(len(a))), language.name(v["source"]), language.name(v["target"])),
                self.f.game_name(v["game"])) if z))
            x.setFlags(x.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            x.setCheckState(Qt.CheckState.Checked if v["enabled"] else Qt.CheckState.Unchecked)
            self.list_box.addItem(x)
        self.list_box.blockSignals(False)
        self.empty_label.setVisible(not self.e.all)
        if self.e.all:
            self.list_box.setCurrentRow(self.e.all.index(chosen) + self.offset if chosen in self.e.all else 0)
        self._refresh()

    @property
    def current(self):
        n = self.list_box.currentRow() - self.offset
        return self.e.all[n] if 0 <= n < len(self.e.all) else None

    def _refresh(self):
        a = self.current
        self.entries.set_databases([a] if a else self.e.all if self.offset else [], self.search_box.text(), self.f.database_name)
        for b in self.buttons:
            b.setEnabled(a is not None)
        self.remove_button.setEnabled(bool(self.e.all))

    def _toggle(self, x):
        self.e.all[self.list_box.row(x) - self.offset].entry["enabled"] = x.checkState() == Qt.CheckState.Checked
        self.e.save()

    def _add(self):
        fs = QFileDialog.getOpenFileNames(self, T("d_add"), self.f.pref.value("database_folder", self.e.folder),
                                          "%s (*.eet *.sst *.csv)" % T("f_db"))[0]
        if not fs:
            return
        self.f.pref.setValue("database_folder", os.path.dirname(fs[0]))

        def work(progress):
            out = [self.e.import_file(x, *self.f.languages, lambda q, n=n: progress((n + q) / len(fs))) for n, x in enumerate(fs)]
            return out[-1]
        self.f.run_task(T("d_adding", name=", ".join(os.path.basename(x) for x in fs[:3]) + ("…" if len(fs) > 3 else "")),
                        work, self._fill_list, self, self._fill_list)

    def _new_database(self):
        n, ok = QInputDialog.getText(self, T("d_new"), T("d_new_name"))
        if ok and n.strip():
            g = self.f.project and self.f.project.game
            self._fill_list(self.e.new(n.strip(), g.id if g and g.eet_name not in ("MCM", "Fomod") else "", *self.f.languages))

    def _remove(self):
        a = self.current
        k = "d_remove_terms" if a.entry.get("personal") else "d_remove_ask"
        if QMessageBox.question(self, T("d_title"), T(k, name=self.f.database_name(a))) == YES:
            self.entries.set_databases([])
            self.e.remove(a)
            self._fill_list()

    def _move(self, n):
        a = self.current
        self.e.move(a, n)
        self._fill_list(a)

    def _export(self):
        a = self.current
        name = re.sub(r'[\\/:*?"<>|]', "_", self.f.database_name(a)) + ".csv"
        x = QFileDialog.getSaveFileName(self, T("d_export"), os.path.join(self.e.folder, name),  # never the folder of the mod
                                        "%s (*.csv);;EET4 (*.eet)" % T("f_csv"))[0]
        if x:
            try:
                n = a.export(x)
            except OSError as e:
                QMessageBox.critical(self, T("d_title"), str(e))
                return
            QMessageBox.information(self, T("d_title"), T("x_done", n=format_number(n)))

    def _remove_entries(self):
        by_database = {}
        for i in self.t.selectionModel().selectedRows():
            v = self.entries.v[i.row()]
            by_database.setdefault(id(v[-1]), (v[-1], []))[1].append(v[0])
        if by_database:
            chosen = self.current
            for a, ids in by_database.values():
                a.delete(ids)
            self._fill_list(chosen)


# ---- import
class ImportDialog(ToolDialog):
    def __init__(self, f, found, changed=(), origin=""):
        self.found, self.changed, self.origin = found, changed, origin
        varying = sum(bool(r.translation) and r.translation != t for r, t, _ in found)
        super().__init__(f, T("i_title"), ok_text=T("i_go"))
        self.v.addWidget(make_label(T("i_found", n=format_number(len(found)), m=format_number(varying))))
        self.empty_radio = QRadioButton(T("i_empty"), checked=True)
        self.v.addWidget(self.empty_radio)
        self.v.addWidget(QRadioButton(T("i_all")))
        self.selected = {id(r) for r in f.selected_rows()}
        self.only_selected = QCheckBox(T("i_selected", n=format_number(len(self.selected))))
        self.only_selected.setVisible(len(self.selected) > 1)
        self.v.addWidget(self.only_selected)
        self.v.addWidget(make_label(T("i_note"), "muted"))
        if changed:
            self.v.addWidget(make_label(T("i_changed", n=format_number(len(changed)))))

    def accept(self):
        super().accept()
        v = {id(r): (t, s) for r, t, s in self.found if (not r.translation or not self.empty_radio.isChecked())
             and (not self.only_selected.isChecked() or id(r) in self.selected)}
        n = self.f.apply([r for r, *_ in self.found if id(r) in v], lambda r: v[id(r)][0], lambda r: v[id(r)][1],
                         origin=self.origin)
        self.f.notify(T("i_done", n=format_number(n)))
        if self.changed:
            self.f.show_only(self.changed, T("i_banner", n=format_number(len(self.changed))))


# ---- checks
class ChecksDialog(ToolDialog):
    def __init__(self, f):
        super().__init__(f, T("c_title"), width=600, close_key="close")
        self.scroll_area = QScrollArea(widgetResizable=True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setMinimumHeight(420)
        self.v.addWidget(self.scroll_area)
        self._fill()

    def _fill(self):
        found = run_checks(self.f.project.rows, self.f.project.game, self.f.languages[1], self.f.project.glossary)
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 8, 0)
        v.addWidget(make_label(T("c_text" if found else "c_ok"), "muted" if found else ""))
        for k in ("chk_glyphs", *(x for x in CHECKS if x != "chk_glyphs"), "chk_slips", "chk_glossary", "chk_names", "chk_differs"):
            rows = found.get(k)
            if not rows:
                continue
            q = QFrame()
            q.setObjectName("card")
            h = QHBoxLayout(q)
            h.setContentsMargins(14, 10, 10, 10)
            t = QVBoxLayout()
            t.setSpacing(2)
            t.addWidget(QLabel("<b>%s</b>&nbsp;&nbsp;%s" % (T(k), format_number(len(rows)))))
            d = make_label(T(k + "_d"), "muted")
            d.setTextFormat(Qt.TextFormat.PlainText)
            t.addWidget(d)
            h.addLayout(t, 1)
            f = {"chk_end": match_edges, "chk_spaces": match_edges, "chk_slips": lambda r: fix_slips(r, self.f.languages[1])}.get(k)
            if f:
                h.addWidget(self.button(T("c_fix"), lambda r=rows, f=f: self._fix(r, f)))
            h.addWidget(self.button(T("c_show"), lambda k=k, r=rows: self._show_rows(k, r)))
            v.addWidget(q)
        v.addStretch(1)
        self.scroll_area.setWidget(w)

    def _fix(self, rows, f):
        n = self.f.apply(rows, f, lambda r: r.state)  # validated rows stay validated
        self.f.notify(T("c_fixed", n=format_number(n)))
        self._fill()

    def _show_rows(self, k, rows):
        self.accept()
        f = self.f
        names = inconsistent_names(f.project.rows) if k == "chk_names" else {}
        g = f.project.glossary
        if k == "chk_glossary":
            names = {id(r): ", ".join("%s → %s" % x for x in g.missing(r)) for r in rows}
        note = lambda r: names.get(id(r), "") or (what_changed(r.translation, fix_slips(r, f.languages[1])) if k == "chk_slips" else "")
        still_wrong = CHECKS.get(k) or ((lambda r, _: fix_slips(r, f.languages[1]) != r.translation) if k == "chk_slips" else
                                        (lambda r, _: bool(g.missing(r))) if k == "chk_glossary" else None)
        f.show_only({id(r): (k, note(r)) for r in rows}, T("only_these", what=T(k), n=format_number(len(rows))),
                    group_identical=k == "chk_differs", watch=still_wrong and (k, rows, still_wrong))


# ---- online translation
class OnlineDialog(ToolDialog):
    CHUNK_CHARS = 4500

    def __init__(self, f, selected_only=False):
        super().__init__(f, T("o_title"), T("t_online_tip"), 660, ok_text=T("o_go"))
        self.empty = [r for r in f.visible_rows() if not r.script and not r.translation and any(map(str.isalpha, r.original))]
        self.selected = [r for r in f.selected_rows() if not r.script]
        self.v.addWidget(make_label("%s · %s" % (T("o_scope"), f.language_pair()), "label"))
        a = QRadioButton(T("o_empty", n=format_number(len(self.empty))), checked=True)
        self.selected_radio = b = QRadioButton(T("o_selected", n=format_number(len(self.selected))), enabled=bool(self.selected))
        self.only_empty = _add_scope_choice(self, a, b, self.selected, selected_only or not self.empty, self.v)
        self.only_empty.toggled.connect(lambda _: self._count())
        self.pages = QTabWidget()
        self.v.addWidget(self.pages, 1)

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 12, 0, 0)
        v.addWidget(make_label(T("o_key_help"), "muted"))
        h = QHBoxLayout()
        self.key_box = QLineEdit(web.decrypt_key(f.pref.value("deepl") or ""), echoMode=QLineEdit.EchoMode.Password,
                                 placeholderText=T("o_key"))
        self.key_box.setAccessibleName(T("o_key"))
        h.addWidget(self.key_box, 1)
        h.addWidget(self.button(T("o_check_key"), self._check_usage))
        v.addLayout(h)
        self.remember_box = QCheckBox(T("o_remember"), checked=True)
        v.addWidget(self.remember_box)
        v.addWidget(self.button(T("gl_menu"), self._open_glossary, T("o_glossary_tip")), 0, Qt.AlignmentFlag.AlignLeft)
        self.count_label, self.quota_label = make_label(""), make_label("", "muted")
        v.addWidget(self.count_label)
        v.addWidget(self.quota_label)
        v.addStretch(1)
        self.pages.addTab(w, T("o_deepl"))

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 12, 0, 0)
        v.addWidget(make_label(T("o_site_help"), "muted"))
        h = QHBoxLayout()
        self.part_box = QComboBox()
        h.addWidget(self.part_box)
        self.copy_button = self.button(T("o_copy"), self._copy, name="primary")
        h.addWidget(self.copy_button)
        h.addStretch(1)
        for name, url in (("DeepL", "https://www.deepl.com/translator"), ("Google", "https://translate.google.com")):
            h.addWidget(self.button(name + " ↗", lambda s=url: QDesktopServices.openUrl(QUrl(s)), url))
        v.addLayout(h)
        self.paste_box = QPlainTextEdit(placeholderText=T("o_paste"))
        self.paste_box.setMinimumHeight(150)
        v.addWidget(self.paste_box, 1)
        self.apply_button = self.button(T("o_apply"), self._use_pasted)
        self.apply_button.setEnabled(False)
        self.paste_box.textChanged.connect(lambda: self.apply_button.setEnabled(bool(self.paste_box.toPlainText().strip())))
        v.addWidget(self.apply_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.pages.addTab(w, T("o_site"))
        self.pages.setCurrentIndex(int(f.pref.value("online_page") or 0))
        self.pages.currentChanged.connect(self._page_changed)
        self.key_box.textChanged.connect(lambda _: self._page_changed())
        a.toggled.connect(lambda _: self._count())
        self._count()
        self._page_changed()

    @property
    def rows(self):
        return _in_scope(self.selected, self.only_empty) if self.selected_radio.isChecked() else self.empty

    def _page_changed(self, _=None):
        n = self.pages.currentIndex()
        self.f.pref.setValue("online_page", n)
        self.ok_button.setVisible(n == 0)
        self.ok_button.setEnabled(bool(self.key_box.text().strip() and self.rows))

    def _count(self):
        texts = list(dict.fromkeys(r.original for r in self.rows))
        self.count_label.setText(T("o_chars", n=format_number(sum(map(len, texts)))))
        self.parts, size = [[]], 0
        for t in texts:
            if self.parts[-1] and size + len(t) + 8 > self.CHUNK_CHARS:
                self.parts.append([])
                size = 0
            self.parts[-1].append(t)
            size += len(t) + 8
        self.part_box.clear()
        self.part_box.addItems([T("o_part", a=n + 1, b=len(self.parts)) for n in range(len(self.parts))])
        self.copy_button.setEnabled(bool(texts))
        self._page_changed()

    def _open_glossary(self):
        GlossaryDialog(self.f, parent=self).exec()

    def _apply(self, d, broken=0, origin="deepl"):
        n = self.f.apply([r for r in self.rows if r.original in d], lambda r: d[r.original], TRANSLATED, origin=origin)
        return T("o_done", n=format_number(n)) + ("\n" + T("o_broken", n=format_number(broken)) if broken else "")

    def _copy(self):
        QGuiApplication.clipboard().setText(web.text_to_copy(self.parts[self.part_box.currentIndex()]))
        self.copy_button.setText(T("o_copied") + " ✓")

    def _use_pasted(self):
        n = self.part_box.currentIndex()
        d = web.parse_pasted(self.paste_box.toPlainText(), self.parts[n])
        if not d:
            QMessageBox.warning(self, T("o_title"), T("o_badpaste"))
            return
        if len(d) < len(self.parts[n]) and QMessageBox.question(
                self, T("o_title"), T("o_partial", n=format_number(len(d)), m=format_number(len(self.parts[n])))) != YES:
            return
        self.f.notify(self._apply(d, origin="site"))
        self.paste_box.clear()
        self.copy_button.setText(T("o_copy"))
        if n + 1 < self.part_box.count():
            self.part_box.setCurrentIndex(n + 1)
        else:
            self.accept()

    def _remember_key(self):
        self.f.pref.setValue("deepl", web.encrypt_key(self.key_box.text().strip()) if self.remember_box.isChecked() else "")

    def _check_usage(self):
        d = web.DeepL(self.key_box.text())

        def finished(x):
            self.quota_label.setText(T("o_quota", a=format_number(x[0]), b=format_number(x[1])))
            self._remember_key()
        if d.key:
            self.f.run_task(T("o_check_key"), lambda _: d.usage(), finished, self)

    def accept(self):
        if self.pages.currentIndex() == 1:
            super().accept()
            return
        f, rows = self.f, self.rows
        source, target = f.languages
        if source == target:
            QMessageBox.warning(self, T("o_title"), T("o_same"))
            return
        self._remember_key()
        d, texts = web.DeepL(self.key_box.text()), list(dict.fromkeys(r.original for r in rows))
        stopped, glossary = [], f.project.glossary

        def work(progress):
            try:
                return d.translate(texts, source, target, progress, lambda: bool(stopped), glossary), None
            except web.WebError as e:
                if getattr(e, "partial", None):
                    return e.partial, e
                raise

        def finished(x):
            out, error = x
            if not (error or stopped):
                QDialog.accept(self)
            text = self._apply(out, 0 if error or stopped else len(texts) - len(out))
            self._count()
            QMessageBox.information(f, T("o_title"), text + ("\n\n%s" % error if error else ""))
        f.run_task(T("o_working"), work, finished, self, stop=stopped)


# ---- replace
class ReplaceDialog(ToolDialog):
    def __init__(self, f):
        super().__init__(f, T("replace_title"), T("t_replace_tip"), 460, ok_text=T("replace"))
        self.a, self.b = QLineEdit(placeholderText=T("find")), QLineEdit(placeholderText=T("replace_with"))
        self.m, self.e = QCheckBox(T("match_case"), checked=True), QCheckBox(T("regex"))
        self.count_label, self.example = make_label(""), make_label("", "muted")
        self.example.setTextFormat(Qt.TextFormat.PlainText)
        for w in (self.a, self.b, self.m, self.e, self.count_label, self.example):
            self.v.addWidget(w)
        self.preview_timer = QTimer(self, singleShot=True, interval=180, timeout=self._preview)
        for w in (self.a, self.b):
            w.textChanged.connect(lambda _: self.preview_timer.start())
        for w in (self.m, self.e):
            w.toggled.connect(lambda _: self.preview_timer.start())
        self.a.setFocus()
        self._preview()

    def _replacer(self):
        """The replacing function; regular expressions accept both \\1 and $1."""
        is_regex, replacement = self.e.isChecked(), self.b.text()
        e = re.compile(self.a.text() if is_regex else re.escape(self.a.text()), 0 if self.m.isChecked() else re.IGNORECASE)
        replace_with = re.sub(r"\$(\d+)", r"\\g<\1>", replacement) if is_regex else lambda _: replacement
        return lambda t: e.sub(replace_with, t)

    def _preview(self):
        self.count_label.setText("")
        self.example.setText("")
        n = 0
        if self.a.text():
            try:
                f = self._replacer()
                v = [(r.translation, x) for r in self.f.visible_rows() if r.translation and not r.script
                     for x in (f(r.translation),) if x != r.translation]
            except (re.error, IndexError):
                self.count_label.setText(T("bad_regex"))
            else:
                n = len(v)
                self.count_label.setText(T("replace_count", n=format_number(n)))
                if v:
                    self.example.setText(what_changed(*v[0])[:200])
        self.ok_button.setEnabled(n > 0)

    def accept(self):
        try:
            f = self._replacer()
            n = self.f.apply(self.f.visible_rows(), lambda r: f(r.translation))
        except (re.error, IndexError):
            QMessageBox.warning(self, T("replace_title"), T("bad_regex"))
            return
        super().accept()
        self.f.notify(T("changed", n=format_number(n)))
