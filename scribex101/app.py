"""The main window: toolbar, table, editor with suggestions, build."""
import hashlib
import json
import os
import sys
import time
import traceback
from html import escape

from PySide6.QtCore import QDateTime, QEvent, QItemSelectionModel, QLibraryInfo, QLocale, QModelIndex, QSettings, QSize, Qt, QThread, QTimer, \
    QTranslator, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QTextOption, QUndoCommand, QUndoGroup, QUndoStack
from PySide6.QtWidgets import QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, \
    QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, \
    QProgressDialog, QPushButton, QSplitter, QStackedWidget, QTabBar, QTableView, QToolButton, QVBoxLayout, QWidget

from . import VERSION, eet, exchange, language, migration, notes, theme, updates
from .assistant import Assistant
from .database import DatabaseList, best_match
from .dialogs import AppearanceDialog, AssistantsDialog, ChecksDialog, DatabasesDialog, FillDialog, GlossaryDialog, GuideDialog, \
    ImportDialog, OnlineDialog, ReplaceDialog, RulesDialog, SaveFormatDialog, SettingsDialog, ToolDialog, format_number, make_label
from .games import GAMES
from .helpers import AMBIGUOUS, CHECKS, FROM_GLOSSARY, FROM_PATTERN, Glossary, Patterns, auto_translate, make_filter, missing_codes, \
    what_changed
from .language import T
from .mcp import DATA, move_old_folder
from .plugin import BuildError
from .project import PLUGIN_EXTENSIONS, READY_STATES, Project
from .row import SUSPECT, TRANSLATED, VALIDATED, origin_name
from .table import CELLS, COLOURS, COLUMNS, COL_EDID, COL_ORIGIN, COL_ORIGINAL, COL_TICK, COL_TRANSLATION, HIDDEN_BY_DEFAULT, \
    SORT_KEYS, WIDTHS, FilterHeader, GroupDelegate, ProgressBar, RowDelegate, RowModel, SuggestionDelegate, codes_differ, one_line, \
    row_colour, row_state_name
from .text_files import TEXT_EXTENSIONS, TextFile

APP_NAME = "ScribeX101"
MAX_TABS = 10
wildcards = lambda extensions: " ".join("*" + e for e in extensions)
N_ALL, N_EMPTY, N_VALIDATED, N_CODES_DIFFER = range(4)  # positions in "counts"


def tooltip(title, text, shortcut=""):
    if shortcut:
        shortcut = "&nbsp;&nbsp;<i>%s</i>" % QKeySequence(shortcut).toString(QKeySequence.SequenceFormat.NativeText)
    return "<b>%s</b>%s<br>%s" % (title.rstrip("…"), shortcut, text)


class Worker(QThread):
    """A function outside the interface thread; it receives `progress(0..1)`."""
    succeeded = Signal(object)
    failed = Signal(object)
    step = Signal(int)

    def __init__(self, f, parent):
        super().__init__(parent)
        self.f = f

    def run(self):
        try:
            self.succeeded.emit(self.f(lambda x: self.step.emit(int(x * 100))))
        except Exception as e:  # ends up in a message to the user
            self.failed.emit((e, traceback.format_exc()))


class RowChange(QUndoCommand):
    def __init__(self, window, entries, name=""):
        """entries: [(row, (translation, state, origin) before, after)]; name tells whether an assistant made the step"""
        super().__init__(name)
        self.f, self.entries = window, entries

    def _set(self, k):
        for v in self.entries:
            self.f.count_row(v[0], -1)
            v[0].translation, v[0].state, v[0].origin = v[k]
            self.f.count_row(v[0], 1)
        self.f.project.modified, self.f.needs_autosave, self.f.touched = True, True, self.entries
        self.f.rows_changed([v[0] for v in self.entries])

    def redo(self):
        self._set(2)

    def undo(self):
        self._set(1)


class Tab:
    """Everything that belongs to an open mod. The window always works on the active one."""
    def __init__(self, window, project=None, opened_path=""):
        self.project, self.opened_path, self.current = project, opened_path, None
        self.counts, self.by_colour, self.by_type = [0] * 4, {}, {}
        self.by_text, self.history, self.touched = {}, {}, ()
        self.watch = self.patterns = None  # the check whose rows are shown; the learned patterns
        self.needs_autosave = self.autosaved = False
        self.sort_order = None  # (column, descending)
        self.saved_copies = {}  # {extension: file} saved besides the working one
        self.reasons, self.banner_text = {}, ""
        # the table as it was left: search, column filters, hidden colours, group, scroll position
        self.search_text, self.column_filters, self.hidden_colours = "", {}, set(HIDDEN_BY_DEFAULT)
        self.codes_only, self.rec_type, self.scroll = False, None, 0
        self.undo = QUndoStack(window)
        self.undo.cleanChanged.connect(lambda on: window._clean_changed(self, on))


def _tab_property(name):
    return property(lambda f: getattr(f.tab, name), lambda f, x: setattr(f.tab, name, x))


def _same_file(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class MainWindow(QMainWindow):
    update_found = Signal(str)
    MAX_TABS = MAX_TABS
    project, opened_path, current, counts, by_colour, by_type, hidden_colours, by_text, history, touched, watch, patterns, \
        needs_autosave, autosaved, sort_order, banner_text, undo = map(_tab_property, (
            "project", "opened_path", "current", "counts", "by_colour", "by_type", "hidden_colours", "by_text", "history", "touched",
            "watch", "patterns", "needs_autosave", "autosaved", "sort_order", "banner_text", "undo"))

    def __init__(self):
        super().__init__()
        self.worker, self.tabs, self.open_queue, self.suggestions = None, [], [], []
        self.save_format = ""  # chosen for Ctrl+S until the program closes
        self.in_background = False  # true while an assistant works on a tab that is not in front
        self.undo_group = QUndoGroup(self)
        self.tab = self.no_tab = Tab(self)  # the active one; an empty one when no mod is open
        os.makedirs(DATA, exist_ok=True)
        self.pref = QSettings(os.path.join(DATA, "settings.ini"), QSettings.Format.IniFormat)
        self.databases = DatabaseList(os.path.join(DATA, "databases"), self._convert_old_data())
        self.translations_folder = os.path.join(DATA, "translations")  # one folder per mod: see mod_folder
        os.makedirs(self.translations_folder, exist_ok=True)
        self.links_file = os.path.join(DATA, "links.json")
        language.set_current(self.pref.value("language") or "en")
        self.languages = (self.pref.value("source") or "en",
                          self.pref.value("target") or language.from_windows(QLocale.system().name()) or "it")
        if not self.pref.value("target") and self.languages[0] == self.languages[1]:
            self.languages = self.languages[0], "it"
        self.setAcceptDrops(True)
        self.setMinimumSize(980, 660)
        self.resize(1360, 860)
        self.setWindowIcon(QIcon(theme.logo()))
        self.scale = 0
        self.text_setters = []  # functions that set the texts: all called again when the language changes
        self._build_ui()
        self._create_actions()
        self.apply_theme()
        self._retranslate()
        if g := self.pref.value("window"):
            self.restoreGeometry(g)
        self._update_titles()
        self.assistant = Assistant(self)

    def _convert_old_data(self):
        d = QProgressDialog("", None, 0, 0)
        d.setWindowTitle(APP_NAME)
        d.setMinimumWidth(360)
        d.setMinimumDuration(1 << 30)  # shown only if a database has to be converted
        d.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)

        def progress(name=""):
            if name:
                language.set_current(self.pref.value("language") or "en")
                d.setLabelText(T("opening", name=name))
                d.show()
            QApplication.processEvents()
        try:
            return migration.run(DATA, self.pref, progress)
        finally:
            d.reset()
            d.deleteLater()

    # ---- preferences
    def option(self, name, default):
        v = self.pref.value(name)
        return default if v is None else str(v).lower() == "true"

    def language_pair(self):
        return "%s → %s" % tuple(map(language.name, self.languages))

    def set_ui_language(self, code):
        self.pref.setValue("language", code)
        language.set_current(code)
        self._retranslate()

    def set_languages(self, source, target):
        if target and self.project and target != self.languages[1]:
            # with a mod open, file names and allowed letters of the build change, so ask first
            if QMessageBox.question(QApplication.activeWindow() or self, APP_NAME, T(
                    "to_ask" if len(self.tabs) == 1 else "to_ask_n", name=self.project.name, n=len(self.tabs),
                    old=language.name(self.languages[1]), new=language.name(target)),
                    defaultButton=QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                self._sync_language_boxes()
                return
        self.languages = source or self.languages[0], target or self.languages[1]
        self.pref.setValue("source", self.languages[0])
        self.pref.setValue("target", self.languages[1])
        if target:
            for x in self.tabs:
                x.project.set_target_language(target)
                self._load_glossary(x.project)
        self._set_text_direction()
        self._sync_language_boxes()
        if self.project:
            self._update_counts()
            self.update_suggestions()

    def _retranslate(self):
        """Sets all texts again in the chosen language, without touching the open work."""
        app = QApplication.instance()
        if getattr(app, "qt_translator", None):
            app.removeTranslator(app.qt_translator)
        app.qt_translator = QTranslator(app)
        if app.qt_translator.load("qtbase_" + language.QT_LOCALES.get(language.current, language.current),
                                  QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(app.qt_translator)
        app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if language.current == "ar" else Qt.LayoutDirection.LeftToRight)
        for f in self.text_setters:
            f()
        self._set_text_direction()
        if self.project:
            self._fill_groups()
            self.count_label.setText(T("rows_shown", n=format_number(len(self.model.visible))))
            self._update_counts()
            self._update_titles()
            self._show_row(self.current)
            self._show_missing()
            self.update_suggestions()
        self.statusBar().clearMessage()
        self.model.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, len(COLUMNS) - 1)
        self.table_view.viewport().update()

    def _set_text_direction(self):
        """Editors flow in the direction of the language they hold."""
        for w, l in ((self.original_edit, self.languages[0]), (self.translation_edit, self.languages[1])):
            o = QTextOption()
            o.setTextDirection(Qt.LayoutDirection.RightToLeft if l == "ar" else Qt.LayoutDirection.LeftToRight)
            w.document().setDefaultTextOption(o)

    def _sync_language_boxes(self):
        for c, l in zip((self.source_box, self.target_box), self.languages):
            c.blockSignals(True)
            c.setCurrentIndex(c.findData(l))
            c.blockSignals(False)

    # ---- construction
    def bind_text(self, f):
        self.text_setters.append(f)
        f()

    def _build_ui(self):
        self.icon_buttons = []  # (button, icon name, colour)
        self.pages = QStackedWidget()
        self.setCentralWidget(self.pages)

        def text(k, name):
            w = QLabel()
            w.setObjectName(name)
            if k:
                self.bind_text(lambda: w.setText(T(k)))
            return w

        def button(k="", icon=None, name="", help_text="", f=None, shortcut="", title="", widget_type=QPushButton):
            b = widget_type()
            b.setObjectName(name)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if icon:
                b.setIconSize(QSize(22, 22) if widget_type is QToolButton else QSize(19, 19))
                self.icon_buttons.append((b, icon, "on_accent" if name == "primary" else "text"))

            def write():
                if k:
                    b.setText(("  " if icon and widget_type is QPushButton else "") + T(k))
                if help_text:
                    b.setToolTip(tooltip(T(title or k), T(help_text), shortcut))
                b.setAccessibleName(T(title or k).rstrip("…") if title or k else "")
            self.bind_text(write)
            if f:
                b.clicked.connect(lambda _=False: f())
            return b

        self.pages.addWidget(self._home_page(text, button))
        workspace = QWidget()
        v = QVBoxLayout(workspace)
        v.setContentsMargins(20, 6, 20, 6)
        v.setSpacing(8)

        # with a single mod the bar is hidden
        b = self.tab_bar = QTabBar(tabsClosable=True, autoHide=True, expanding=False, drawBase=False)
        b.setObjectName("mod")
        b.setElideMode(Qt.TextElideMode.ElideMiddle)
        b.setUsesScrollButtons(True)
        self.bind_text(lambda: b.setAccessibleName(T("open_mods")))
        b.currentChanged.connect(self._tab_changed)
        b.tabCloseRequested.connect(self.close_tab)
        v.addWidget(b)

        # header
        h = QHBoxLayout()
        h.setSpacing(4)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.title_label, self.subtitle_label = text("", "title"), text("", "muted")
        names.addWidget(self.title_label)
        names.addWidget(self.subtitle_label)
        h.addLayout(names, 1)
        self.undo_button = button("", "undo", "icon", "undo_tip", self.undo_step, "Ctrl+Z", "undo")
        self.redo_button = button("", "redo", "icon", "redo_tip", self.redo_step, "Ctrl+Y", "redo")
        for b, signal in ((self.undo_button, self.undo_group.canUndoChanged), (self.redo_button, self.undo_group.canRedoChanged)):
            b.setEnabled(False)
            signal.connect(b.setEnabled)
        for b in (self.undo_button, self.redo_button, button("", "open", "icon", "open_tip", self.open, "Ctrl+O", "open"),
                  button("", "save", "icon", "save_tip", self.save, "Ctrl+S", "save")):
            h.addWidget(b)
        h.addSpacing(8)
        self.link_button = button("", "plugin", "", "link_tip", self.link_plugin, title="link")
        h.addWidget(self.link_button)
        h.addSpacing(4)
        h.addWidget(button("compile", "build", "primary", "compile_tip", self.build, "Ctrl+B"))
        v.addLayout(h)
        self.progress_bar = ProgressBar()
        v.addWidget(self.progress_bar)

        h = QHBoxLayout()
        h.setSpacing(2)
        self.tool_buttons = []
        for k, icon, f, shortcut in (("t_auto", "fill", self.fill, "F5"), ("t_online", "online", self.online, "F12"),
                                     ("t_import", "import", self.import_file, "Ctrl+I"), ("t_db", "database", self.database, "F3"),
                                     ("t_check", "checks", self.check, "F7"),
                                     ("t_replace", "replace", self.replace, "Ctrl+H"),
                                     ("t_compare", "compare", self.compare, "")):
            b = button(k, icon, "tool", k + "_tip", f, shortcut, widget_type=QToolButton)
            self.tool_buttons.append(b)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            h.addWidget(b)
        h.addStretch(1)
        self.search_box = QLineEdit(clearButtonEnabled=True)
        self.search_box.setMinimumWidth(170)
        self.search_box.setMaximumWidth(380)
        self.search_icon = self.search_box.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self.bind_text(lambda: (self.search_box.setPlaceholderText(T("find").rstrip("…")),
                                self.search_box.setToolTip(tooltip(T("find"), T("search") + "<br>" + T("search_tip"), "Ctrl+F"))))
        h.addWidget(self.search_box, 2)
        v.addLayout(h)

        h = self.colour_row = QHBoxLayout()
        h.setSpacing(4)
        self.all_button = button("", name="filter", help_text="flt_all_tip", title="flt_all", f=self.all_rows)
        h.addWidget(self.all_button)
        self.colour_buttons = {}
        for k, t, _ in COLOURS:
            b = self.colour_buttons[k] = QPushButton(objectName="tint", checkable=True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=k: self.toggle_colour(k))
            self.bind_text(lambda b=b, t=t: (b.setAccessibleName(T(t)), b.setToolTip(
                tooltip(T(t), (T("flt_script_tip") + "<br>" if t == "st_script" else "") + T("colour_tip")))))
            h.addWidget(b)
        self.codes_button = button("", name="filter", help_text="flt_tags_tip", title="flt_tags", f=lambda: self.apply_filters())
        self.codes_button.setCheckable(True)
        h.addWidget(self.codes_button)
        h.addStretch(1)
        self.count_label = text("", "muted")
        h.addWidget(self.count_label)
        v.addLayout(h)

        self.banner = QWidget()
        self.banner.setObjectName("notice")
        self.banner.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        h = QHBoxLayout(self.banner)
        h.setContentsMargins(14, 6, 8, 6)
        self.banner_label = make_label("")
        h.addWidget(self.banner_label, 1)
        h.addWidget(button("show_all", f=self.all_rows))
        self.banner.hide()
        v.addWidget(self.banner)

        halves = QSplitter(Qt.Orientation.Vertical)
        top = QSplitter(Qt.Orientation.Horizontal)
        g = self.groups = QListWidget()
        self.group_delegate = GroupDelegate(g)
        g.setItemDelegate(self.group_delegate)
        g.setMouseTracking(True)
        g.setMinimumWidth(130)
        g.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bind_text(lambda: g.setAccessibleName(T("col_group")))
        g.currentRowChanged.connect(lambda _: self.apply_filters())
        top.addWidget(g)
        top.addWidget(self._create_table())
        top.setStretchFactor(1, 1)
        top.setCollapsible(1, False)
        top.setSizes([215, 1100])
        halves.addWidget(top)
        halves.addWidget(self._editor_panel(text, button))
        halves.setStretchFactor(0, 1)
        halves.setSizes([600, 215])
        halves.setChildrenCollapsible(False)
        v.addWidget(halves, 1)
        self.pages.addWidget(workspace)

        for w in (self.tab_bar, *self.colour_buttons.values()):
            w.installEventFilter(self)
        self.filter_timer = QTimer(self, singleShot=True, interval=200, timeout=self.apply_filters)
        self.suggest_timer = QTimer(self, singleShot=True, interval=90, timeout=self.update_suggestions)
        self.autosave_timer = QTimer(self, interval=20_000, timeout=self._autosave)
        self.missing_timer = QTimer(self, singleShot=True, interval=120, timeout=self._show_missing)
        self.translation_edit.textChanged.connect(self.missing_timer.start)
        self.statusBar().setSizeGripEnabled(False)  # created now: appearing later it would shift the buttons
        self.update_found.connect(self._show_new_version)
        self.autosave_timer.start()
        self.search_box.textChanged.connect(lambda _: self.filter_timer.start())
        self.header.filters_changed.connect(self.filter_timer.start)

    def _home_page(self, text, button):
        w = QWidget()
        outer = QHBoxLayout(w)
        v = QVBoxLayout()
        outer.addStretch(1)
        outer.addLayout(v, 0)
        outer.addStretch(1)
        v.addStretch(2)
        l = QLabel()
        l.setPixmap(theme.logo(72))
        h = QHBoxLayout()
        h.setSpacing(16)
        h.addWidget(l)
        h.addWidget(QLabel(APP_NAME, objectName="banner"))
        h.addStretch(1)
        v.addLayout(h)
        v.addSpacing(12)
        v.addWidget(text("home_title", "big"))
        t = text("home_text", "muted")
        t.setWordWrap(True)
        t.setMinimumWidth(560)
        v.addWidget(t)
        v.addSpacing(14)
        h = QHBoxLayout()
        self.source_box, self.target_box = QComboBox(), QComboBox()
        for c, k in ((self.source_box, "from_language"), (self.target_box, "to_language")):
            for x, data in language.MOD_LANGUAGES.items():
                c.addItem(data[0], x)
            c.setMinimumWidth(210)
            q = QVBoxLayout()
            q.setSpacing(4)
            e = text(k, "label")
            e.setBuddy(c)
            q.addWidget(e)
            q.addWidget(c)
            h.addLayout(q)
            h.addSpacing(10)
        self._sync_language_boxes()
        self.source_box.currentIndexChanged.connect(lambda _: self.set_languages(self.source_box.currentData(), None))
        self.target_box.currentIndexChanged.connect(lambda _: self.set_languages(None, self.target_box.currentData()))
        h.addStretch(1)
        v.addLayout(h)
        v.addSpacing(14)
        h = QHBoxLayout()
        b = button("open_file", "open", "primary", f=self.open)
        b.setMinimumHeight(42)
        h.addWidget(b)
        h.addWidget(button("guide", f=self.show_guide))
        h.addWidget(button("settings", f=self.show_settings))
        h.addStretch(1)
        v.addLayout(h)
        v.addSpacing(22)
        self.recent_title = text("recent_title", "label")
        v.addWidget(self.recent_title)
        self.recent_list = QVBoxLayout()
        self.recent_list.setSpacing(6)
        v.addLayout(self.recent_list)
        v.addStretch(3)
        return w

    def _create_table(self):
        self.model = RowModel()
        t = self.table_view = QTableView()
        t.setModel(self.model)
        self.row_delegate = RowDelegate(t)
        t.setItemDelegate(self.row_delegate)
        t.setMouseTracking(True)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        t.setWordWrap(False)
        t.setShowGrid(False)
        t.setMinimumHeight(120)
        t.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        t.verticalHeader().hide()
        o = self.header = FilterHeader(t)
        t.setHorizontalHeader(o)
        o.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        o.setHighlightSections(False)
        o.setSectionsClickable(True)
        o.setMinimumSectionSize(14)
        o.sectionClicked.connect(self._sort_by)
        for c, n in enumerate(WIDTHS):
            o.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive if n > 40 else QHeaderView.ResizeMode.Fixed if n else
                                   QHeaderView.ResizeMode.Stretch)
        for c, w in o.filter_boxes.items():
            self.bind_text(lambda c=c, w=w: (w.setAccessibleName(T("col_filter", name=self.model.headerData(c, Qt.Orientation.Horizontal))),
                                             w.setToolTip(tooltip(w.accessibleName(), T("search_tip")))))
        self.bind_text(lambda: (o.clear_button.setAccessibleName(T("clear_filters")), o.clear_button.setToolTip(T("clear_filters"))))
        o.clear_button.clicked.connect(lambda _=False: self.all_rows())
        t.clicked.connect(self._tick_clicked)
        t.selectionModel().currentRowChanged.connect(self._row_selected)
        t.doubleClicked.connect(lambda i: i.column() != COL_TICK and self.translation_edit.setFocus())
        t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        t.customContextMenuRequested.connect(lambda q: self.rows_menu.exec(t.viewport().mapToGlobal(q))
                                             if t.indexAt(q).isValid() else None)
        self.no_rows_label = QLabel(t)
        self.bind_text(lambda: self.no_rows_label.setText(T("no_rows")))
        self.no_rows_label.setObjectName("muted")
        self.no_rows_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        QVBoxLayout(t).addWidget(self.no_rows_label)
        self.no_rows_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.no_rows_label.hide()
        return t

    def _editor_panel(self, text, button):
        w = QWidget()
        g = QVBoxLayout(w)
        g.setContentsMargins(0, 2, 0, 0)
        g.setSpacing(8)
        s = QSplitter(Qt.Orientation.Horizontal)
        s.setChildrenCollapsible(False)
        self.original_edit, self.translation_edit = QPlainTextEdit(readOnly=True), QPlainTextEdit()
        self.bind_text(lambda: self.translation_edit.setPlaceholderText(T("type_here")))
        self.suggestion_list = QListWidget()
        self.suggestion_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.suggestion_list.setMouseTracking(True)
        self.suggestion_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.suggestion_delegate = SuggestionDelegate(self.suggestion_list)
        self.suggestion_list.setItemDelegate(self.suggestion_delegate)
        self.suggestion_list.itemClicked.connect(lambda i: self.use(self.suggestion_list.row(i)))
        for k, x in (("original", self.original_edit), ("translation", self.translation_edit), ("suggestions", self.suggestion_list)):
            self.bind_text(lambda x=x, k=k: x.setAccessibleName(T(k)))
            q = QWidget()
            l = QVBoxLayout(q)
            l.setContentsMargins(0, 0, 0, 0)
            l.setSpacing(5)
            e = text(k, "label")
            if x is self.translation_edit:
                self.missing_label = text("", "muted")
                self.missing_label.linkActivated.connect(self._insert_missing)
                self.bind_text(lambda: self.missing_label.setToolTip(T("missing_tip")))
                h = QHBoxLayout()
                h.setSpacing(12)
                h.addWidget(e)
                h.addWidget(self.missing_label, 1)
                l.addLayout(h)
            else:
                l.addWidget(e)
            if x is self.suggestion_list:
                self.suggestions_panel = q
                self.bind_text(lambda e=e: e.setToolTip(tooltip(T("suggestions"), T("sug_tip"))))
                self.no_suggestions_label = make_label("", "muted")
                self.add_database_button = button("sug_add", f=self.database)
                l.addWidget(self.no_suggestions_label)
                l.addWidget(self.add_database_button, 0, Qt.AlignmentFlag.AlignLeft)
            else:
                x.setTabChangesFocus(True)
            l.addWidget(x, 1)
            if x is self.suggestion_list:
                l.addStretch(0)
            s.addWidget(q)
        s.setSizes([430, 430, 360])
        g.addWidget(s, 1)
        h = QHBoxLayout()
        self.location_label = text("", "muted")
        self.location_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        h.addWidget(self.location_label, 1)
        h.addWidget(button("copy_original", help_text="copy_tip", f=self.copy_original, shortcut="F8"))
        h.addWidget(button("next_empty", help_text="next_tip", f=self.next_empty, shortcut="Ctrl+G"))
        b = button("validate_next", "check", "primary", "validate_tip", self.validate, "Ctrl+Return")
        self.bind_text(lambda: b.setText("  %s   Ctrl+↵" % T("validate_next")))
        h.addWidget(b)
        self.translation_edit.installEventFilter(self)
        g.addLayout(h)
        return w

    def apply_theme(self, toggle=False):
        """Applies the theme; with toggle=True switches between light and dark and remembers it."""
        if toggle:
            is_dark = theme.contrast("#ffffff", self.t["background"]) > theme.contrast("#000000", self.t["background"])
            self.pref.setValue("theme", "light" if is_dark else "dark")
            self.pref.remove("colour_background")
        t = self.t = theme.compose(self.pref)
        theme.apply(QApplication.instance(), t)
        self.table_view.verticalHeader().setDefaultSectionSize(t["row_height"])
        if self.scale != t["scale"]:
            self.scale = t["scale"]
            for c, n in enumerate(WIDTHS):
                if n:
                    self.table_view.setColumnWidth(c, round(n * self.scale) if n > 40 else n)
        style = Qt.ToolButtonStyle.ToolButtonTextUnderIcon if self.option("tool_labels", True) else \
            Qt.ToolButtonStyle.ToolButtonIconOnly
        for b in self.tool_buttons:
            b.setToolButtonStyle(style)
        self.suggestions_panel.setVisible(self.option("suggestions_panel", True))
        on = self.option("origin_column", True)
        self.table_view.setColumnHidden(COL_ORIGIN, not on)
        if not on:
            self.header.filter_boxes[COL_ORIGIN].clear()  # a hidden filter must not hide rows
        self.row_delegate.t = self.suggestion_delegate.t = self.group_delegate.t = self.progress_bar.t = t
        self.row_delegate.tick_icons = {on: theme.icon("check", t["validated" if on else "muted"]) for on in (True, False)}
        self.header.clear_button.setIcon(theme.icon("eraser", t["muted"]))
        for k, b in self.colour_buttons.items():
            b.setIcon(theme.swatch(t[k], t["muted"]))
        self.groups.doItemsLayout()
        for b, name, c in self.icon_buttons:
            b.setIcon(theme.icon(name, t[c], t["border"] if c == "text" else t["muted"]))
        self.search_icon.setIcon(theme.icon("search", t["muted"]))
        self.table_view.viewport().update()
        self.progress_bar.update()

    def _create_actions(self):
        self.project_actions = []
        w = self.brand = QWidget()  # without self Python destroys it
        h = QHBoxLayout(w)
        h.setContentsMargins(8, 7, 22, 0)
        h.setSpacing(7)
        x = QLabel()
        x.setPixmap(theme.logo(18))
        h.addWidget(x)
        h.addWidget(QLabel(APP_NAME, objectName="brand"))
        self.menuBar().setCornerWidget(w)

        def action(menu, k, f, shortcut=None, needs_project=True, **v):
            x = QAction(self)
            self.bind_text(lambda: x.setText(T(k, **v)))
            x.triggered.connect(lambda _=False: f())
            if shortcut:
                x.setShortcuts([QKeySequence(t) for t in shortcut.split("|")])
            menu.addAction(x)
            if needs_project:
                self.project_actions.append(x)
            return x

        def menu(k):
            m = self.menuBar().addMenu("")
            self.bind_text(lambda: m.setTitle(T(k)))
            return m

        m = menu("m_file")
        action(m, "open", self.open, "Ctrl+O", False)
        self.recent_menu = m.addMenu("")
        self.bind_text(lambda: self.recent_menu.setTitle(T("recent")))
        self._fill_recent()
        m.addSeparator()
        action(m, "save", self.save, "Ctrl+S")
        action(m, "save_as", lambda: self.save_as(".eet"), "Ctrl+Shift+S", ext=".eet")
        self.sst_action = action(m, "save_as", lambda: self.save_as(".sst"), ext=".sst")
        action(m, "x_menu", self.export)
        self.xml_actions = [action(m, "x_xml", lambda q=q: self.export(q), app=n)
                            for q, n in ((exchange.XT, "xTranslator"), (exchange.EET, "EET4"))]
        m.addSeparator()
        action(m, "link_menu", self.link_plugin)
        action(m, "compile", self.build, "Ctrl+B")
        m.addSeparator()
        action(m, "next_mod", lambda: self.cycle_tab(1), "Ctrl+Tab|Ctrl+PgDown")
        action(m, "prev_mod", lambda: self.cycle_tab(-1), "Ctrl+Shift+Tab|Ctrl+PgUp")
        action(m, "close_mod", self.close_tab, "Ctrl+W")
        m.addSeparator()
        action(m, "settings", self.show_settings, "Ctrl+,", False)
        action(m, "exit", self.close, None, False)

        m = menu("m_edit")
        for k, f, shortcut, signal in (("undo", self.undo_step, "Ctrl+Z", self.undo_group.canUndoChanged),
                                       ("redo", self.redo_step, "Ctrl+Y|Ctrl+Shift+Z", self.undo_group.canRedoChanged)):
            x = action(m, k, f, shortcut, False)
            x.setEnabled(False)
            signal.connect(x.setEnabled)
        m.addSeparator()
        action(m, "find", lambda: (self.search_box.setFocus(), self.search_box.selectAll()), "Ctrl+F")
        action(m, "replace_menu", self.replace, "Ctrl+H")

        m = self.rows_menu = menu("m_rows")
        action(m, "validate_next", self.validate, "Ctrl+Return|Ctrl+Enter")
        action(m, "validate_sel", lambda: self.set_state(VALIDATED), "F10")
        action(m, "unvalidate", lambda: self.set_state(TRANSLATED), "Shift+F10")
        action(m, "mark_suspect", lambda: self.set_state(SUSPECT), "Ctrl+Shift+F10")
        m.addSeparator()
        action(m, "copy_original", self.copy_original, "F8|Ctrl+D")
        action(m, "clear", self.clear_translations, "Ctrl+Del")
        action(m, "identical", self.apply_to_identical, "Ctrl+F6")
        action(m, "add_terms", self.add_terms, "Ctrl+F10")
        action(m, "gl_add", self.add_to_glossary, "Ctrl+Shift+G")
        m.addSeparator()
        self.fill_actions = [action(m, "t_auto", self.fill_now, "F5")]
        action(m, "t_online", lambda: self.online(True), "F12")
        m.addSeparator()
        action(m, "next_empty", self.next_empty, "Ctrl+G")

        m = menu("m_tools")
        self.fill_actions.append(action(m, "t_auto", self.fill))
        action(m, "t_online", self.online)
        action(m, "t_import", self.import_file, "Ctrl+I|Ctrl+L")
        m.addSeparator()
        action(m, "t_db", self.search_databases, "F3", False)
        action(m, "gl_menu", self.glossary)
        action(m, "r_title", lambda: RulesDialog(self).exec(), None, False)
        m.addSeparator()
        action(m, "t_check", self.check, "F7")
        action(m, "t_compare", self.compare)
        m.addSeparator()
        action(m, "mcp_menu", lambda: AssistantsDialog(self).exec(), None, False)
        m = menu("m_view")
        action(m, "ap_menu", lambda: AppearanceDialog(self).exec(), None, False)
        action(m, "theme_toggle", lambda: self.apply_theme(True), "Ctrl+T", False)
        m = menu("m_help")
        action(m, "guide", self.show_guide, "F1", False)
        links = self.links_menu = m.addMenu("")
        self.bind_text(lambda: links.setTitle(T("links")))
        for k, url in updates.LINKS.items():
            action(links, k, lambda url=url: QDesktopServices.openUrl(QUrl(url)), None, False)
        action(m, "about", self.show_about, None, False)
        for n in range(9):
            x = QAction(self)
            x.setShortcut("Ctrl+%d" % (n + 1))
            x.triggered.connect(lambda _=False, n=n: self.use(n))
            self.addAction(x)
        for x in self.project_actions:
            x.setEnabled(False)
        self.show_fill()

    # ---- window state
    def notify(self, text, ms=7000):
        self.statusBar().showMessage(text.replace("\n", "  ·  "), ms)

    def show_skipped_databases(self):
        if self.databases.skipped:
            QMessageBox.warning(self, APP_NAME, T("db_skipped", names="\n".join(v["name"] for _, v in self.databases.skipped)))

    def look_for_updates(self):
        """At startup, unless the user turned it off. The answer comes from another thread."""
        if self.option("check_updates", True):
            updates.check(self.update_found.emit)

    def _show_new_version(self, v):
        b = QPushButton(T("new_version", v=v))
        b.setToolTip(T("new_version_tip"))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _=False: QDesktopServices.openUrl(QUrl(updates.RELEASES_PAGE)))
        self.statusBar().addPermanentWidget(b)

    def game_name(self, id):
        return GAMES[id].name if id in GAMES else id

    def database_name(self, a):
        return T("my_terms") if a.entry.get("personal") else a.name

    def database_origin(self, a):
        """The origin to write on rows that come from this database."""
        return "db:" + ("" if a.entry.get("personal") else a.name)

    def active_databases(self):
        g = self.project and self.project.game
        return self.databases.active(g.id if g else "", self.languages)

    def _update_titles(self):
        p = self.project
        self.setWindowTitle("%s[*] · %s" % (p.name, APP_NAME) if p else APP_NAME)
        self.setWindowModified(bool(p and p.modified))
        self.link_button.setText("  " + (p.plugin.name if p and p.plugin else T("link")))
        if p:
            self.title_label.setText(p.name + (" •" if p.modified else ""))
        names = [x.project.name for x in self.tabs]
        for n, x in enumerate(self.tabs):
            q, f = x.project, x.project.path or x.opened_path
            where = " · " + os.path.basename(os.path.dirname(os.path.abspath(f))) if names.count(q.name) > 1 else ""
            self.tab_bar.setTabText(n, (q.name + where).replace("&", "&&") + (" •" if q.modified else ""))
            self.tab_bar.setTabToolTip(n, f)

    def count_row(self, r, sign):
        k = row_colour(r)
        self.by_colour[k] = self.by_colour.get(k, 0) + sign
        if r.script:
            return
        t = self.by_type.setdefault(r.rec_type, [0, 0, 0])  # validated, translated, all
        for n, on in enumerate((k == "validated", r.translation, True)):
            t[n] += sign * bool(on)
        for n, on in enumerate((True, not r.translation, k == "validated", r.translation and codes_differ(r))):
            self.counts[n] += sign * bool(on)

    def _recount(self):
        self.counts, self.by_colour, self.by_type, self.by_text = [0] * 4, {}, {}, {}
        for r in self.project.rows:
            self.count_row(r, 1)
            if not r.script:
                self.by_text.setdefault(r.original, []).append(r)

    def _label_colours(self):
        """The name next to the main colours while there is room, otherwise only the number."""
        row = self.colour_row
        for names in (True, False):
            for k, t, always in COLOURS:
                n = format_number(self.by_colour.get(k, 0))
                self.colour_buttons[k].setText("%s  %s" % (T(t), n) if names and (always or k in ("other", "suspect")) else n)
            row.invalidate()
            if row.sizeHint().width() <= self.width() - 40:
                break

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.project:
            self._label_colours()

    def _fill_groups(self, chosen=None):
        """The group list, left of the table. Not needed with a single group."""
        g = self.groups
        chosen = chosen or self._current_group()
        g.blockSignals(True)
        g.clear()
        for k in ("", *sorted(k for k in self.by_type if k)):
            i = QListWidgetItem(g)
            i.setData(Qt.ItemDataRole.UserRole, k)
            i.setToolTip(language.type_name(k) if k else T("all_types"))
            if k == (chosen or ""):
                g.setCurrentItem(i)
        if g.currentRow() < 0:
            g.setCurrentRow(0)
        g.blockSignals(False)
        g.setVisible(g.count() > 2)

    def _current_group(self):
        i = self.groups.currentItem()
        return i.data(Qt.ItemDataRole.UserRole) if i else None

    def _update_counts(self):
        total, empty = self.counts[N_ALL], self.counts[N_EMPTY]
        self.all_button.setText("%s  %s" % (T("flt_all"), format_number(total)))
        for k, t, always in COLOURS:  # the rare ones appear only if present
            b, n = self.colour_buttons[k], self.by_colour.get(k, 0)
            b.setChecked(k not in self.hidden_colours)
            b.setVisible(always or bool(n))
        self.codes_button.setText("%s  %s" % (T("flt_tags"), format_number(self.counts[N_CODES_DIFFER])))
        self.codes_button.setVisible(bool(self.counts[N_CODES_DIFFER]) or self.codes_button.isChecked())
        self._label_colours()
        for n in range(self.groups.count()):
            i = self.groups.item(n)
            k = i.data(Qt.ItemDataRole.UserRole)
            v, f, q = self.by_type.get(k, (0, 0, 0)) if k else (self.counts[N_VALIDATED], total - empty, total)
            code, name = k.strip("_") or T("all_types"), language.type_name(k).rpartition(" · ")[0] if k else ""
            i.setData(Qt.ItemDataRole.UserRole + 1, (code, name, "%s / %s" % (format_number(v), format_number(q))))
            i.setData(Qt.ItemDataRole.AccessibleTextRole, "%s %s" % (code, name))
            i.setToolTip("<b>%s</b><br>%s" % (language.type_name(k) if k else T("all_types"),
                                              T("group_tip", v=format_number(v), t=format_number(f), n=format_number(q))))
        g = self.project.game
        bar = self.progress_bar
        bar.translated, bar.validated = ((total - empty) / total, self.counts[N_VALIDATED] / total) if total else (0, 0)
        bar.update()
        self.subtitle_label.setText(" · ".join(x for x in (  # rounded down: 100 means really finished
            g.name if g else "", self.language_pair(),
            ("\u2067%s\u2069" if language.current == "ar" else "%s") %
            T("done_pct", t=int(100 * bar.translated), v=int(100 * bar.validated))) if x))

    def apply_filters(self):
        if not self.project:
            return
        self.commit_text()
        q, column_filters = self.search_box.text().strip(), self.header.filter_texts()
        matches, rec_type = make_filter(q) if q else None, self._current_group()
        hidden_colours, codes_only = self.hidden_colours, self.codes_button.isChecked()
        cells = dict(CELLS)
        columns = [(cells[c], make_filter(x)) for c, x in column_filters.items()]
        self.row_delegate.search_terms = {c: x.casefold() for c in cells
                                          if (x := column_filters.get(c) or (q if c in (COL_EDID, COL_ORIGINAL, COL_TRANSLATION) else ""))
                                          and x[0] not in "!=" and "||" not in x and "&&" not in x}
        d, rows = self.model.reasons, self.project.rows
        visible = [i for i, r in enumerate(rows)
                   if (not rec_type or r.rec_type == rec_type) and (id(r) in d if d else True) and row_colour(r) not in hidden_colours and
                   (not codes_only or r.translation and not r.script and codes_differ(r)) and
                   all(f(cell(r)) for cell, f in columns) and
                   (not matches or matches(r.original, r.translation, r.edid, r.id_text.lower()))]
        if self.sort_order:
            sort_key = SORT_KEYS[self.sort_order[0]]
            visible.sort(key=lambda i: sort_key(rows[i]), reverse=self.sort_order[1])
        remaining = self.current
        self.model.set_rows(rows, visible)
        self.no_rows_label.setVisible(not visible)
        self.count_label.setText(T("rows_shown", n=format_number(len(visible))))  # before _update_counts, which measures the row
        self.banner.setVisible(bool(d))
        self.banner_label.setText(self.banner_text)
        self._update_counts()
        n = next((k for k, i in enumerate(visible) if rows[i] is remaining), 0)
        if visible:
            self._go_to(n)
        else:
            self._row_selected(QModelIndex())

    def _sort_by(self, c):
        """First click: ascending; second: descending; third: mod order."""
        self.sort_order = (c, False) if not self.sort_order or self.sort_order[0] != c else None if self.sort_order[1] else (c, True)
        o = self.table_view.horizontalHeader()
        o.setSortIndicatorShown(bool(self.sort_order))
        if self.sort_order:
            o.setSortIndicator(c, Qt.SortOrder.DescendingOrder if self.sort_order[1] else Qt.SortOrder.AscendingOrder)
        self.apply_filters()

    def show_only(self, reasons, banner_text, group_identical=False, watch=None):
        """Shows only some rows, with a banner that says so and a button to go back.

        watch: (check name, rows, function), to show in the banner how many are left."""
        self.model.reasons, self.banner_text, self.watch = reasons, banner_text, watch
        self._set_filters()
        self.sort_order = (COL_ORIGINAL, False) if group_identical else None
        self.table_view.horizontalHeader().setSortIndicatorShown(False)
        self.apply_filters()

    def _set_filters(self, search="", column_filters={}, hidden_colours=HIDDEN_BY_DEFAULT, codes_only=False, rec_type=None):
        """Sets the filters without refreshing the table. By default clears them all."""
        widgets = (self.search_box, self.header, *self.header.filter_boxes.values())
        for w in widgets:
            w.blockSignals(True)
        self.search_box.setText(search)
        for c, w in self.header.filter_boxes.items():
            w.setText(column_filters.get(c, ""))
        for w in widgets:
            w.blockSignals(False)
        self.hidden_colours = set(hidden_colours)
        self.codes_button.setChecked(codes_only)
        self._fill_groups(rec_type or " ")

    def toggle_colour(self, k):
        self.hidden_colours = self.hidden_colours ^ {k}
        self.apply_filters()

    def show_only_colour(self, k):
        """Double click on a colour: only that one; if already alone, all again."""
        others = {x for x, _, _ in COLOURS} - {k}
        self.hidden_colours = set(HIDDEN_BY_DEFAULT) if self.hidden_colours == others else others
        self.apply_filters()

    def _tick_clicked(self, i):
        """The tick column: validates the row or removes the validation."""
        if i.column() != COL_TICK:
            return
        self.commit_text()
        r = i.data(Qt.ItemDataRole.UserRole)
        if r.translation and not r.script:
            on = r.state != VALIDATED
            self.apply([r], state=VALIDATED if on else TRANSLATED)
            if on:
                self._learn([r])

    def all_rows(self):
        self._set_filters()
        self.header.setSortIndicatorShown(False)
        self.model.reasons, self.banner_text, self.sort_order, self.watch = {}, "", None, None
        self.apply_filters()

    def _go_to(self, n):
        i = self.model.index(n, 0)
        self.table_view.selectionModel().setCurrentIndex(i, QItemSelectionModel.SelectionFlag.ClearAndSelect |
                                                         QItemSelectionModel.SelectionFlag.Rows)
        self.table_view.scrollTo(i)

    def _row_selected(self, i, _=None):
        self.commit_text()
        r = self.current = self.project.rows[self.model.visible[i.row()]] if i.isValid() else None
        self._show_row(r)
        self.suggest_timer.start()

    def _show_row(self, r):
        self.original_edit.setPlainText(r.original if r else "")
        self.translation_edit.setPlainText(r.translation if r else "")
        self.translation_edit.setReadOnly(r is None or r.script)
        d = self.model.reasons.get(id(r)) if r else None
        self.location_label.setText(" " if r is None else " · ".join(x for x in (
            row_state_name(r), "%s %s" % (r.rec_type, r.id_text), r.edid, "%s %d" % (r.field, r.occ),
            "%s: %s" % (T("col_origin"), origin_name(r.origin)) if r.origin else "",
            T("tags_differ") if r.translation and not r.script and codes_differ(r) else "",
            "%s: %s" % (T(d[0]), one_line(d[1])[:120]) if d and d[1] else "") if x))

    # ---- suggestions
    def suggestions_for(self, r):
        """Suggestions for a row: identical translations, previous versions, similar ones, terms."""
        entries = []
        seen = {r.translation} if r else set()

        def add(text, source, exact=True, is_term=False, origin="hand"):
            if text and text not in seen:
                seen.add(text)
                entries.append(dict(text=text, source=source, exact=exact, is_term=is_term, origin=origin))
        active_databases = self.active_databases()
        if r and not r.script and r.original.strip():
            g = self.project.glossary
            if (x := g.exact(r.original)) is not None:
                add(x, T("gl_name"), origin="glossary")
            else:
                for _, _, o, t in g.find(r.original):
                    add(t, "%s: %s" % (T("gl_name"), o), is_term=True)
            for x in self.by_text.get(r.original, ()):
                if x is not r:
                    add(x.translation, T("sug_mod"), origin="mod")
            for t in reversed(self.history.get(id(r), ())):
                add(t, T("sug_before"), origin="before")
            if id(r) in self.project.previous:
                o, t = self.project.previous[id(r)]
                add(t, T("sug_old", d=what_changed(one_line(o), one_line(r.original))[:160]), False, origin="before")
            x = self._current_patterns().translate(r.original)
            similar, terms = [], []
            for a in active_databases:
                n, known, k = self.database_name(a), set(), self.database_origin(a)
                for o, t, *_ in a.exact_matches(r.original)[:4]:
                    known.add(o)
                    add(t, n if o == r.original else "%s · %s" % (n, one_line(o)[:80]), o == r.original, origin=k)
                if len(r.original) < 700:
                    similar += [(p, o, t, n, k) for p, o, t in a.similar(r.original) if o not in known]
                terms += [(o, t, n) for o, t in a.terms(r.original)]
            if x:
                add(x[0], "%s · %s" % (T("sug_pattern"), x[1]), False, origin="pattern")
            for p, o, t, n, k in sorted(similar, reverse=True)[:6]:
                add(t, "%s · %s" % (T("sug_similar", p=int(p * 100), o=one_line(o)[:80]), n), False, origin=k)
            for o, t, n in terms[:8]:
                add(t, "%s · %s" % (T("sug_term", o=o), n), False, True)
        return entries[:16]

    def update_suggestions(self):
        active_databases, entries = self.active_databases(), self.suggestions_for(self.current)
        self.suggestions = entries
        self.suggestion_list.clear()
        for v in self.suggestions:
            i = QListWidgetItem()
            i.setData(Qt.ItemDataRole.UserRole, v)
            i.setData(Qt.ItemDataRole.AccessibleTextRole, v["text"])
            i.setToolTip("%s\n\n%s\n%s" % (v["text"][:900], v["source"], T("sug_insert" if v["is_term"] else "sug_use")))
            self.suggestion_list.addItem(i)
        self.suggestion_list.setVisible(bool(entries))
        self.no_suggestions_label.setVisible(not entries)
        self.no_suggestions_label.setText(T("sug_none" if active_databases else "sug_nodb"))
        self.add_database_button.setVisible(not active_databases)

    def _current_patterns(self):
        """The patterns of the work so far, refreshed now and then; in huge mods only by the automatic filling."""
        if len(self.project.rows) > 15000:
            return Patterns(())
        if not self.patterns or abs(self.patterns[1] - self.undo.index()) > 15:
            self.patterns = Patterns(self.project.rows), self.undo.index()
        return self.patterns[0]

    def _show_missing(self):
        """Codes and numbers of the original still missing in the translation: a click inserts them."""
        r, t = self.current, self.translation_edit.toPlainText()
        self.missing = missing_codes(r.original, t)[:8] if r and t.strip() and not r.script else []
        self.missing_label.setText("%s %s" % (T("missing"), "&nbsp;&nbsp;".join(
            '<a href="%d" style="color:%s">%s</a>' % (n, self.t["suspect"], escape(x[:40])) for n, x in enumerate(self.missing)))
            if self.missing else "")

    def _insert_missing(self, n):
        if int(n) < len(self.missing):
            self.translation_edit.insertPlainText(self.missing[int(n)])
            self.translation_edit.setFocus()

    def use(self, n):
        if self.current is None or n >= len(self.suggestions):
            return
        v = self.suggestions[n]
        if v["is_term"]:
            self.translation_edit.insertPlainText(v["text"])
        else:
            self.translation_edit.setPlainText(v["text"])
            self.commit_text(v["origin"])
        self.translation_edit.setFocus()

    # ---- changes
    def commit_text(self, origin="hand"):
        """Commits the editor text to the row, and to identical rows that are still empty."""
        r = self.current
        if r is None or r.script:
            return
        t = self.translation_edit.toPlainText()
        if t == r.translation.replace("\r\n", "\n").replace("\r", "\n"):
            return
        if "\r\n" in r.original:  # the editor only uses LF: restore the line breaks of the mod
            t = t.replace("\n", "\r\n")
        others = [x for x in self.by_text.get(r.original, ()) if x is not r and x.state != VALIDATED and
                  x.translation in ("", r.translation)] if t and self.option("group_identical", True) else []
        self.apply([r, *others], lambda _: t, origin=lambda x: origin if x is r else "mod")
        if others:
            self.notify(T("also_identical", n=format_number(len(others))))

    def apply(self, rows, text=None, state=None, name="", origin=None):
        """Changes the rows in a single undoable step. text, state and origin: values or functions of the row.

        Without origin the previous one is kept: a bulk correction does not make a row hand-written."""
        entries = []
        for r in rows:
            before = r.translation, r.state, r.origin
            was_modified = self.project.modified
            if self.project.change(r, text(r) if text else None, state(r) if callable(state) else state):
                if r.translation != before[0]:
                    r.origin = "" if not r.translation else r.origin if origin is None else origin(r) if callable(origin) else origin
                entries.append((r, before, (r.translation, r.state, r.origin)))
                if before[0] and before[0] != r.translation:
                    s = self.history.setdefault(id(r), [])
                    if before[0] in s:
                        s.remove(before[0])
                    s.append(before[0])
            r.translation, r.state, r.origin = before
            self.project.modified = was_modified
        if entries:
            self.undo.push(RowChange(self, entries, name))
        return len(entries)

    def rows_changed(self, rows):
        if self.in_background:  # not the mod on screen: refreshed when it comes back to the front
            return
        self.model.refresh(rows)
        if self.current is not None and any(r is self.current for r in rows):
            self._show_row(self.current)
            self.suggest_timer.start()
        self._update_counts()
        self._update_titles()
        if self.watch:
            k, all_rows, f = self.watch
            n = sum(bool(r.translation and f(r, self.project.game)) for r in all_rows)
            self.banner_label.setText(T("c_left", what=T(k), n=format_number(len(all_rows)), m=format_number(n)))

    def _clean_changed(self, tab, on):
        """Undoing everything returns to the state on disk: nothing left to save."""
        if tab in self.tabs:
            tab.project.modified = not on
            self._update_titles()

    def undo_step(self, step=None):
        """Undoes and goes to the changed row, if it is among those shown."""
        self.commit_text()
        self.touched = ()
        (step or self.undo.undo)()
        r = self.touched[0][0] if self.touched else None
        if r is not None and r is not self.current:
            n = next((k for k, i in enumerate(self.model.visible) if self.project.rows[i] is r), None)
            if n is not None:
                self._go_to(n)

    def redo_step(self):
        self.undo_step(self.undo.redo)

    def eventFilter(self, w, e):
        """In the editor Ctrl+Z undoes the typing; when nothing is left, the changes to the rows."""
        if w is self.tab_bar and e.type() == QEvent.Type.MouseButtonRelease and e.button() == Qt.MouseButton.MiddleButton:
            if (n := w.tabAt(e.position().toPoint())) >= 0:
                self.close_tab(n)
                return True
        if e.type() == QEvent.Type.MouseButtonDblClick and w in self.colour_buttons.values():
            self.show_only_colour(next(k for k, b in self.colour_buttons.items() if b is w))
            return True
        if w is self.translation_edit and e.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            for key, d, f in ((QKeySequence.StandardKey.Undo, w.document().isUndoAvailable, self.undo_step),
                              (QKeySequence.StandardKey.Redo, w.document().isRedoAvailable, self.redo_step)):
                if e.matches(key) and not d():
                    if e.type() == QEvent.Type.KeyPress:
                        f()
                    e.accept()
                    return True
        return super().eventFilter(w, e)

    def visible_rows(self):
        return [self.project.rows[i] for i in self.model.visible]

    def selected_rows(self):
        return [self.project.rows[self.model.visible[i.row()]] for i in self.table_view.selectionModel().selectedRows()]

    def set_state(self, state):
        self.commit_text()
        self.apply(self.selected_rows(), state=state)
        if state == VALIDATED:
            self._learn(self.selected_rows())

    def _learn(self, rows):
        if self.option("learn", False):
            self._add_to_terms(rows)

    def _add_to_terms(self, rows):
        v = [(r.original, r.translation, r.rec_type, r.field, r.edid) for r in rows if r.translation and not r.script]
        return self.databases.personal("", self.languages, "My terms").add(v, True) if v else 0

    def add_terms(self):
        self.commit_text()
        self.notify(T("added_terms", n=format_number(self._add_to_terms(self.selected_rows()))))

    def apply_to_identical(self):
        self.commit_text()
        r = self.current
        if r and r.translation:
            n = self.apply([x for x in self.by_text.get(r.original, ()) if x is not r and x.state != VALIDATED],
                           lambda _: r.translation, origin="mod")
            self.notify(T("changed", n=format_number(n)))

    def validate(self):
        r = self.current
        if r is None:
            self.commit_text()
            return
        if self.translation_edit.toPlainText() and not r.script and (r.state != VALIDATED or self.translation_edit.toPlainText() !=
                                                                     r.translation.replace("\r\n", "\n").replace("\r", "\n")):
            self.undo.beginMacro("")  # text and validation are undone together
            self.commit_text()
            self.apply([r], state=VALIDATED)
            self.undo.endMacro()
        else:
            self.commit_text()
        self._learn([r])
        n = self.table_view.currentIndex().row()
        if n + 1 < len(self.model.visible):
            self._go_to(n + 1)
        self.translation_edit.setFocus()

    def copy_original(self):
        self.commit_text()
        self.apply(self.selected_rows(), lambda r: r.original, origin="original")

    def clear_translations(self):
        self.commit_text()
        self.apply(self.selected_rows(), lambda r: "")

    def next_empty(self):
        self.commit_text()
        v, n = self.model.visible, self.table_view.currentIndex().row()
        for k in (*range(n + 1, len(v)), *range(0, n + 1)):
            r = self.project.rows[v[k]]
            if not r.script and not r.translation:
                self._go_to(k)
                self.translation_edit.setFocus()
                return
        self.notify(T("no_more"))

    # ---- long tasks and errors
    def run_task(self, text, f, on_success, parent=None, on_error=None, stop=None, on_failure=None):
        """Runs f(progress) in a thread behind a wait dialog, then calls on_success(result).

        With stop (a list) there is a cancel button, which appends to it. on_failure(exception) replaces the error message:
        used when an assistant is waiting for an answer."""
        if self.worker:
            return
        d = QProgressDialog(text, T("cancel") if stop is not None else None, 0, 0, parent or self)
        d.setWindowTitle(APP_NAME)
        d.setWindowModality(Qt.WindowModality.WindowModal)
        d.setMinimumDuration(300)
        d.setMinimumWidth(360)
        d.setAutoClose(False)
        d.setAutoReset(False)
        d.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        w = self.worker = Worker(f, self)
        self.tab_bar.setEnabled(False)  # the wait dialog appears after a moment: meanwhile the mod must not change

        def finish(ok, x):
            w.wait()
            self.worker = None
            self.tab_bar.setEnabled(True)
            w.step.disconnect()
            d.blockSignals(True)
            d.reset()  # stops the internal timer, which would reopen it above the messages that follow
            d.close()
            d.deleteLater()
            if on_failure:
                try:
                    on_success(x) if ok else on_failure(x[0])
                except Exception as e:  # the assistant expects an answer in any case
                    on_failure(e)
            elif ok:
                on_success(x)
            else:
                self.show_error(x, parent)
                if on_error:
                    on_error()
        w.step.connect(lambda n: (d.setMaximum(100), d.setValue(n)))
        w.succeeded.connect(lambda x: finish(True, x))
        w.failed.connect(lambda x: finish(False, x))
        if stop is not None:
            d.canceled.connect(lambda: stop.append(1))
        w.start()

    def show_error(self, x, parent=None):
        e, trace = x
        known = isinstance(e, (ValueError, BuildError, OSError)) and not isinstance(e, UnicodeError)
        text = e.strerror + ": " + str(e.filename) if isinstance(e, OSError) and e.strerror else str(e)
        m = QMessageBox(QMessageBox.Icon.Critical, APP_NAME, text[:1].upper() + text[1:] if known and text else
                        T("unexpected"), parent=parent or self)
        rows = getattr(e, "rows", None)
        if rows:
            m.setDetailedText("\n".join("%s %s %s: %s\n    %s" % (r.rec_type, r.id_text, r.field, p, one_line(r.translation))
                                        for r, p in rows[:500]))
        elif not known:
            m.setDetailedText(trace)
        m.exec()

    # ---- autosave of unsaved work
    def _autosave_file(self, path):
        return os.path.join(DATA, "backups", hashlib.md5(os.path.normcase(os.path.abspath(path)).encode()).hexdigest()
                            + ".eet")

    def _autosave(self):
        if self.worker:
            return
        started = time.monotonic()
        for x in self.tabs:
            p = x.project
            if not p.modified or not x.needs_autosave:
                continue
            try:
                f = self._autosave_file(x.opened_path)
                os.makedirs(os.path.dirname(f), exist_ok=True)
                eet.write(f, p.rows, p.eet_file or eet.EetFile(p.game.eet_name if p.game else ""))
                notes.write_origins(f + ".json", p.rows)
                x.needs_autosave, x.autosaved = False, True
            except (OSError, ValueError):
                pass  # retries on the next round
        # a huge mod takes longer: save it less often
        self.autosave_timer.setInterval(int(max(20, 60 * (time.monotonic() - started)) * 1000))

    def _remove_autosave(self):
        self.autosaved = False
        if self.project:
            for x in ("", ".json"):
                try:
                    os.remove(self._autosave_file(self.opened_path) + x)
                except OSError:
                    pass

    def _offer_autosave(self):
        f, p = self._autosave_file(self.opened_path), self.project
        if not os.path.isfile(f):
            return
        saved_at = QLocale(language.QT_LOCALES.get(language.current, language.current)).toString(
            QDateTime.fromSecsSinceEpoch(int(os.path.getmtime(f))), QLocale.FormatType.ShortFormat)
        B = QMessageBox.StandardButton
        x = QMessageBox.question(self, APP_NAME, T("restore_ask", name=p.name, time=saved_at), B.Yes | B.No | B.Cancel, B.Yes)
        if x == B.No:
            self._remove_autosave()
        if x != B.Yes:  # with Esc the copy stays, and the question returns next time
            return
        try:
            others = eet.read(f)[1]
            notes.read_origins(f + ".json", others)
        except (OSError, ValueError):
            return
        if [r.original for r in others] == [r.original for r in p.rows]:
            v = {id(r): a for r, a in zip(p.rows, others)}
        else:
            other = Project(self.languages)
            other.rows, other.path = others, f
            v = {id(r): type("V", (), dict(translation=t, state=s, origin="")) for r, t, s in p.take_from(other)}
        self.apply([r for r in p.rows if id(r) in v], lambda r: v[id(r)].translation, lambda r: v[id(r)].state,
                   origin=lambda r: v[id(r)].origin)

    # ---- files
    def leave(self):
        """False if the user wants to stay on the unsaved work."""
        if not self.project:
            return True
        self.commit_text()
        if not self.project.modified:
            if self.autosaved:  # all changes undone: the copy of this session is not needed
                self._remove_autosave()
            return True
        B = QMessageBox.StandardButton
        x = QMessageBox.question(self, APP_NAME, T("ask_save", name=self.project.name), B.Save | B.Discard | B.Cancel, B.Save)
        if x == B.Discard:
            self._remove_autosave()
        return self.save() if x == B.Save else x == B.Discard

    def _open_filter(self, csv=False):
        everything = PLUGIN_EXTENSIONS + (".eet", ".sst") + TEXT_EXTENSIONS + ((".csv",) if csv else ())
        return "%s (%s);;%s (*)" % (T("f_open"), wildcards(everything), T("f_all"))

    def open(self, paths=None):
        """Opens one or more files, each in its tab. One already open comes to the front."""
        if self.worker:
            return
        if not paths:
            paths = QFileDialog.getOpenFileNames(self, T("open").rstrip("…"), self.pref.value("folder", ""),
                                                 self._open_filter())[0]
        self.open_queue = [paths] if isinstance(paths, str) else list(paths)
        self._open_next()

    def tab_index(self, path):
        """The index of the tab that has this file, or -1."""
        return next((n for n, x in enumerate(self.tabs) if _same_file(x.project.path or x.opened_path, path)), -1)

    def _open_next(self):
        while self.open_queue:
            path = self.open_queue.pop(0)
            if (n := self.tab_index(path)) >= 0:
                self.tab_bar.setCurrentIndex(n)
                continue
            if len(self.tabs) >= MAX_TABS:
                self.open_queue = []
                QMessageBox.information(self, APP_NAME, T("tabs_full", n=MAX_TABS))
                return
            existing = self.translations_of(path)
            if existing and QMessageBox.question(self, APP_NAME, T("beside_ask", name=os.path.basename(existing[0]))) == \
                    QMessageBox.StandardButton.Yes:
                path = existing[0]
                if (n := self.tab_index(path)) >= 0:
                    self.tab_bar.setCurrentIndex(n)
                    continue
            languages = self.languages
            self.run_task(T("opening", name=os.path.basename(path)), lambda _: self.read_file(path, languages),
                          lambda p: self._opened(p, path), on_error=self._open_next)
            return

    def read_file(self, path, languages):
        return Project.open(path, languages, notes.mod_of(self.links_file, path))

    def translations_of(self, path):
        """Existing translations of a mod, next to it or saved elsewhere, most recent first."""
        v = Project.translations_beside(path) if path.lower().endswith(PLUGIN_EXTENSIONS) else []
        if path.lower().endswith(PLUGIN_EXTENSIONS + TEXT_EXTENSIONS):
            v += [f for f in notes.translations_of(self.links_file, path) if not any(_same_file(f, x) for x in v)]
        return sorted(v, key=os.path.getmtime, reverse=True)

    def mod_folder(self, p, kind):
        """The folder of a mod for saves, builds or exports, created on the first save."""
        d = os.path.join(self.translations_folder, notes.mod_name(p))
        for x in ("saves", "builds", kind):
            os.makedirs(os.path.join(d, x), exist_ok=True)
        return os.path.join(d, kind)

    def _remove_empty_folders(self, p):
        """Cancelling the file choice must leave no empty folders behind."""
        d = os.path.join(self.translations_folder, notes.mod_name(p))
        if not any(files for _, _, files in os.walk(d)):
            for x in ("saves", "builds", "exports", ""):
                try:
                    os.rmdir(os.path.join(d, x))  # removes only empty folders
                except OSError:
                    pass

    def _in_translations_folder(self, path):
        return os.path.normcase(os.path.abspath(path)).startswith(os.path.normcase(os.path.abspath(self.translations_folder)) + os.sep)

    def _remember_mod(self, p, f):
        try:
            if p.plugin:
                notes.remember_mod(self.links_file, f, p.plugin)
        except OSError:
            pass  # the translation is saved: the mod can always be linked by hand

    def _opened(self, p, path, ask=True):
        if p.languages[1] != self.languages[1]:
            p.set_target_language(self.languages[1])
        notes.read_origins(notes.path(DATA, "origins", p), p.rows)
        self._load_glossary(p)
        self._leave_tab()
        self.tab = Tab(self, p, path)
        self.tabs.append(self.tab)
        self._recount()
        self.tab_bar.blockSignals(True)
        self.tab_bar.setCurrentIndex(self.tab_bar.addTab(p.name))
        self.tab_bar.blockSignals(False)
        self._show_tab()
        self._remember_recent(path)
        if p.sst_file and not p.plugin:
            self.notify(T("sst_hint"), 12000)
        if ask:
            self._offer_autosave()
            self._open_next()

    # ---- glossary
    @staticmethod
    def _load_glossary(p):
        p.glossary = Glossary(notes.read_glossary(notes.path(DATA, "glossaries", p)))

    def save_glossary(self, entries):
        p = self.project
        p.glossary = Glossary(entries)
        notes.write_glossary(notes.path(DATA, "glossaries", p), p.glossary.entries)

    def glossary(self, new=None):
        self.commit_text()
        GlossaryDialog(self, new).exec()
        self.update_suggestions()

    def add_to_glossary(self):
        """The part selected in the original with that selected in the translation; without a selection, the whole row if short."""
        self.commit_text()
        o, t = (w.textCursor().selectedText().strip() for w in (self.original_edit, self.translation_edit))
        r = self.current
        if not o and r and len(r.original) <= 60 and "\n" not in r.original:
            o, t = r.original, t or r.translation
        self.glossary((o, "" if t == o else t))

    # ---- tabs
    def _leave_tab(self):
        """Before switching: commits what is being typed and remembers the state of the table."""
        x = self.tab
        if x.project:
            self.commit_text()
            self.filter_timer.stop()
            x.search_text, x.column_filters = self.search_box.text(), self.header.filter_texts()
            x.codes_only, x.rec_type = self.codes_button.isChecked(), self._current_group()
            x.reasons, x.scroll = self.model.reasons, self.table_view.verticalScrollBar().value()

    def _show_tab(self):
        """Brings the active tab to the front, as it was left."""
        x, p = self.tab, self.tab.project
        self.undo_group.addStack(x.undo)
        self.undo_group.setActiveStack(x.undo)
        self.model.reasons = x.reasons
        self._show_row(x.current)  # first: the editor must no longer hold the text of the other mod
        o = self.table_view.horizontalHeader()
        o.setSortIndicatorShown(bool(x.sort_order))
        if x.sort_order:
            o.setSortIndicator(x.sort_order[0], Qt.SortOrder.DescendingOrder if x.sort_order[1] else Qt.SortOrder.AscendingOrder)
        self._set_filters(x.search_text, x.column_filters, x.hidden_colours, x.codes_only, x.rec_type)
        for v in self.project_actions:
            v.setEnabled(True)
        for v in (self.sst_action, *self.xml_actions):
            v.setEnabled(not isinstance(p.plugin, TextFile))
        self.pages.setCurrentIndex(1)
        self.apply_filters()
        self.table_view.verticalScrollBar().setValue(x.scroll)
        self._update_titles()

    def _tab_changed(self, n):
        if 0 <= n < len(self.tabs) and self.tabs[n] is not self.tab:
            self._leave_tab()
            self.tab = self.tabs[n]
            self._show_tab()

    def cycle_tab(self, step):
        if self.tabs and not self.worker:
            self.tab_bar.setCurrentIndex((self.tab_bar.currentIndex() + step) % len(self.tabs))

    def close_tab(self, n=None):
        """Closes a mod, asking if there is unsaved work. After the last one, back to the home page."""
        if self.worker or not self.tabs:
            return False
        if n is not None:
            self.tab_bar.setCurrentIndex(n)
        if not self.leave():
            return False
        closed, n = self.tab, self.tab_bar.currentIndex()
        del self.tabs[n]
        self.tab_bar.blockSignals(True)
        self.tab_bar.removeTab(n)
        self.tab_bar.blockSignals(False)
        for t in (self.filter_timer, self.suggest_timer, self.missing_timer):
            t.stop()
        self.undo_group.removeStack(closed.undo)
        closed.undo.deleteLater()
        if self.tabs:
            self.tab = self.tabs[self.tab_bar.currentIndex()]
            self._show_tab()
            return True
        self.tab, self.suggestions = self.no_tab, []
        self.model.reasons = {}
        self._show_row(None)
        self.model.set_rows([], [])
        for x in self.project_actions:
            x.setEnabled(False)
        self.pages.setCurrentIndex(0)
        self._update_titles()
        return True

    def _remember_recent(self, path):
        path = os.path.abspath(path)
        if not self._in_translations_folder(path):  # "Open" stays where the mods are
            self.pref.setValue("folder", os.path.dirname(path))
        self.pref.setValue("recent", [path, *(x for x in self._recent_files() if x != path)][:8])
        self._fill_recent()

    def _recent_files(self):
        r = self.pref.value("recent") or []
        return [r] if isinstance(r, str) else list(r)

    def _fill_recent(self):
        self.recent_menu.clear()
        existing = [f for f in self._recent_files() if os.path.isfile(f)]
        for f in existing:
            self.recent_menu.addAction(os.path.basename(f), lambda f=f: self.open(f)).setToolTip(f)
        self.recent_menu.setEnabled(bool(existing))
        while self.recent_list.count():
            self.recent_list.takeAt(0).widget().deleteLater()
        self.recent_title.setVisible(bool(existing))
        for f in existing[:4]:
            b = QPushButton(os.path.basename(f))
            b.setObjectName("recent")
            b.setToolTip(f)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, f=f: self.open(f))
            self.recent_list.addWidget(b)

    def save(self):
        self.commit_text()
        p = self.project
        ext = ".eet" if isinstance(p.plugin, TextFile) else self.save_format  # text files only have .eet
        if not ext:
            d = SaveFormatDialog(self)
            if not d.exec():
                return False
            ext = d.extension()
            if d.always.isChecked():
                self.save_format = ext
        f = p.path if p.path.lower().endswith(ext) else self.tab.saved_copies.get(ext)
        return self._save_to(f) if f else self.save_as(ext)

    def save_as(self, ext):
        self.commit_text()
        f = QFileDialog.getSaveFileName(self, T("save_as", ext=ext).rstrip("…"),
                                        os.path.join(self.mod_folder(self.project, "saves"), self.project.suggested_name(ext)),
                                        "EET4 (*.eet)" if ext == ".eet" else "xTranslator (*.sst)")[0]
        if not f:
            self._remove_empty_folders(self.project)
            return False
        return self._save_to(f if f.lower().endswith(ext) else f + ext)

    def write_file(self, f):
        """Writes the translation to the file; if it is the working file, nothing is left to save. -> rows written"""
        p = self.project
        if self.tab_index(f) not in (-1, self.tabs.index(self.tab)):
            raise ValueError(T("e_opentab", name=os.path.basename(f)))
        n = p.save(f)
        try:
            notes.write_origins(notes.path(DATA, "origins", p), p.rows)
        except OSError:
            pass  # the translation is saved: the origin is only a hint
        self._remember_mod(p, f)
        self.tab.saved_copies[os.path.splitext(f)[1].lower()] = f
        if not p.modified:
            self.undo.setClean()
            self.needs_autosave = False
            self._remove_autosave()
            self.opened_path = f  # from here on the autosave copy belongs to this file
        self._update_titles()
        self._remember_recent(f)
        return n

    def _save_to(self, f):
        p = self.project
        sst = f.lower().endswith(".sst")
        validate = sst and any(r.state == VALIDATED for r in p.rows)
        script = sum(r.field == "SCDA" and bool(r.translation) for r in p.rows) if sst else 0
        try:
            n = self.write_file(f)
        except Exception as e:
            self.show_error((e, traceback.format_exc()))
            return False
        n = n if sst else self.counts[N_ALL]  # script rows are there but are not counted for the translator
        self.notify(T("saved", n=format_number(n), file=os.path.basename(f)) + (". " + T("sst_no_validated") if validate else ""), 9000)
        if script:
            QMessageBox.information(self, APP_NAME, T("sst_scripts", n=format_number(script)))
        return True

    def export(self, xml=""):
        """The shown rows as .csv, or as xTranslator or EET4 XML."""
        self.commit_text()
        p = self.project
        base = os.path.join(self.mod_folder(p, "exports"), os.path.splitext(os.path.basename(p.path or p.plugin.path))[0])
        program = {exchange.XT: "xTranslator", exchange.EET: "EET4"}.get(xml)
        f = QFileDialog.getSaveFileName(self, (T("x_xml", app=program) if xml else T("x_menu")).rstrip("…"),
                                        "%s_%s.xml" % (base, program) if xml else base + ".csv",
                                        "%s (*.xml)" % program if xml else "%s (*.csv)" % T("f_csv"))[0]
        if f:
            try:
                n = p.export_xml(f, self.visible_rows(), xml) if xml else p.export_csv(f, self.visible_rows())
                self.notify(T("x_done", n=format_number(n)) + (". " + T("x_only") if xml else ""), 9000)
            except OSError as e:
                self.show_error((e, ""))
        else:
            self._remove_empty_folders(p)

    def link_plugin(self, on_success=None):
        p = self.project
        ext = (os.path.splitext(p.plugin.name)[1],) if isinstance(p.plugin, TextFile) else PLUGIN_EXTENSIONS + TEXT_EXTENSIONS
        base = os.path.dirname(p.path or p.plugin.path)
        if self._in_translations_folder(p.path or p.plugin.path):
            base = self.pref.value("folder", "")
        f = QFileDialog.getOpenFileName(self, T("pick_original"), base,
                                        "%s (%s)" % (T("f_plugin"), wildcards(ext)))[0]
        if not f:
            return
        self.commit_text()
        entries = p.glossary.entries

        def finished(_):
            if p.path:
                self._remember_mod(p, p.path)
            self._load_glossary(p)
            if entries and not p.glossary:  # linking the plugin may change the name under which the glossary is kept
                self.save_glossary(entries)
            self.current = None
            if p.sst_file:  # the rows were rebuilt: the history refers to the old ones
                was_modified = p.modified
                self.undo.clear()
                if was_modified:
                    self.undo.resetClean()
                p.modified = was_modified
                self.history, self.patterns = {}, None
            self.model.reasons, self.watch = {}, None
            self._recount()
            self.apply_filters()
            self._update_titles()
            if p.orphans:
                QMessageBox.information(self, APP_NAME, T("orphans", n=format_number(p.orphans)))
            if callable(on_success):
                on_success()
        self.run_task(T("reading"), lambda _: p.link(f), finished)

    def build(self):
        self.commit_text()
        p = self.project
        if not p.plugin:
            if QMessageBox.question(self, APP_NAME, T("ask_plugin")) == QMessageBox.StandardButton.Yes:
                self.link_plugin(self.build)
            return
        validated = sum(r.state == VALIDATED and bool(r.translation) for r in p.rows)
        translated = sum(r.state == TRANSLATED and bool(r.translation) for r in p.rows)
        others = sum(bool(r.translation) and r.state not in READY_STATES and not r.script for r in p.rows)
        d = ToolDialog(self, T("compile"), T("compile_tip"), 460, T("choose_dest"))
        d.v.addWidget(QLabel("<b>%s</b> · %s · %s" % (p.plugin.name, p.plugin.game.name, self.language_pair())))
        d.v.addWidget(make_label(T("build_counts", v=format_number(validated), o=format_number(translated),
                                     u=format_number(self.counts[N_EMPTY]))))
        only_validated = QCheckBox(T("only_validated"))
        others_box = QCheckBox(T("also_others", n=format_number(others)))
        others_box.setVisible(bool(others))
        only_validated.toggled.connect(others_box.setDisabled)
        d.v.addWidget(only_validated)
        d.v.addWidget(others_box)
        odd = [r for r in p.rows if r.translation and not r.script and r.state in READY_STATES and
               any(CHECKS[k](r, None) for k in ("chk_tags", "chk_numbers"))]
        if odd:
            h = QHBoxLayout()
            h.addWidget(make_label(T("b_differ", n=format_number(len(odd)))), 1)
            h.addWidget(d.button(T("b_look"), lambda: d.done(2)))
            d.v.addLayout(h)
        notices = [] if p.plugin.game.tested else [T("untested", game=p.plugin.game.name)]
        if language.MOD_LANGUAGES[self.languages[1]][1] != "cp1252":
            notices.append(T("fonts"))
        for x in notices:
            d.v.addWidget(make_label(x, "muted"))
        result = d.exec()
        if result == 2:
            self.show_only({id(r): ("chk_tags" if CHECKS["chk_tags"](r, None) else "chk_numbers", "") for r in odd},
                           T("b_differ", n=format_number(len(odd))))
        if result != 1:
            return
        states = (VALIDATED,) if only_validated.isChecked() else READY_STATES
        if others_box.isChecked() and not only_validated.isChecked():
            states = tuple({r.state for r in p.rows if not r.script})
        folder = self.mod_folder(p, "builds")
        if p.plugin.localized:
            f = QFileDialog.getExistingDirectory(self, T("strings_folder"), folder)
        else:
            name = p.plugin.translated_name() if isinstance(p.plugin, TextFile) else p.plugin.name
            ext = (os.path.splitext(name)[1],)
            while True:
                f = QFileDialog.getSaveFileName(self, T("save_built"), os.path.join(folder, name),
                                                "%s (%s)" % (T("f_plugin"), wildcards(ext)))[0]
                if f and not os.path.splitext(f)[1]:
                    f += ext[0]
                if not f or not os.path.exists(f) or not os.path.samefile(f, p.plugin.path):
                    break
                QMessageBox.warning(self, APP_NAME, T("e_overwrite"))
        if not f:
            self._remove_empty_folders(p)
            return
        self.run_task(T("building", name=p.plugin.name), lambda progress: p.build(f, states, progress), self._built)

    def _built(self, res):
        problems = [(T(k), L) for k, L in (("r_changed", res.mismatched), ("r_missing", res.not_found),
                                          ("r_badread", res.misplaced), ("r_glyphs", [r for r, _ in res.warnings]),
                                          ("r_long", res.too_long), ("r_links", res.lost_links)) if L]
        if not problems and not res.menu:
            QMessageBox.information(self, APP_NAME, T("built_done"))
            return
        text = T("built_text", n=format_number(res.applied)) + "\n" + "\n".join(res.written)
        text += "".join("\n\n%s: %s" % (t, format_number(len(L))) for t, L in problems)
        if res.menu:
            text += "\n\n" + T("b_menu", n=format_number(res.menu))
        m = QMessageBox(QMessageBox.Icon.Warning if problems else QMessageBox.Icon.Information, T("built"), text, parent=self)
        if problems:
            m.setDetailedText("\n\n".join(t + "\n" + "\n".join("%s %s %s %d: %s" % (r.rec_type, r.id_text, r.field, r.occ,
                                          one_line(r.original)[:160]) for r in L[:500]) for t, L in problems))
        m.addButton(QMessageBox.StandardButton.Ok)
        open_button = m.addButton(T("b_folder"), QMessageBox.ButtonRole.ActionRole)
        open_button.clicked.connect(lambda _=False: QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(res.written[0]))))
        m.exec()

    # ---- tools
    def show_fill(self):
        """Auto-fill can be turned off: a hidden action also ignores its shortcut."""
        for x in (self.tool_buttons[0], *self.fill_actions):
            x.setVisible(self.option("fill", True))

    def fill(self, selected_only=False):
        self.commit_text()
        FillDialog(self, selected_only).exec()

    def databases_for_filling(self):
        """The databases used for unattended translation: normally only those of the same game."""
        g, v = self.project.game, self.active_databases()
        if g and not self.option("auto_other_games", False) and g.eet_name not in ("MCM", "Fomod"):
            v = [a for a in v if a.entry["game"] in ("", g.id)]
        return v

    def fill_rows(self, rows, on_success, on_failure=None, name=""):
        """Translates the rows with the options chosen in the dialog, then calls on_success([(row, origin name)])."""
        active_databases, rules = self.databases_for_filling(), self.rules() if self.option("auto_rules", True) else []
        identical, numbers, punctuation, patterns = (self.option("auto_" + k, True) for k in (
            "identical", "numbers", "punctuation", "patterns"))
        all_rows = self.project.rows
        names = {id(a): self.database_origin(a) for a in active_databases}
        codes = {"": "mod", None: "rule", FROM_PATTERN: "pattern", AMBIGUOUS: "mod", FROM_GLOSSARY: "glossary"}
        glossary = self.project.glossary

        def lookup(s):
            x = best_match(s, active_databases, numbers, punctuation)
            return x and (x[0], names[id(x[1])])

        def work(progress):
            try:
                return auto_translate(rows, all_rows, lookup if active_databases else None, rules, identical, progress, patterns,
                                      glossary)
            finally:
                for a in active_databases:  # the connection of this thread
                    a.close()

        def finished(out):
            v = [r for r in rows if id(r) in out]
            before = {id(r): r.translation for r in v}
            origin_code = lambda r: codes.get(out[id(r)][1], out[id(r)][1])
            self.apply(v, lambda r: out[id(r)][0], name=name, origin=origin_code)
            on_success([(r, T("a_conflict") if out[id(r)][1] == AMBIGUOUS else origin_name(origin_code(r)))
                        for r in v if r.translation != before[id(r)]])
        self.run_task(T("a_working"), work, finished, on_failure=on_failure)

    def fill_now(self):
        """F5: the selected rows, without dialogs. Among several rows, validated ones are not touched."""
        self.commit_text()
        v = [r for r in self.selected_rows() if not r.script]
        v = v if len(v) == 1 else [r for r in v if r.state != VALIDATED]
        if v:
            self.fill_rows(v, lambda c: self.notify(
                T("a_done", n=format_number(len(c))) + " · " + ", ".join(dict.fromkeys(x for _, x in c)) if c else T("a_none")))

    def search_databases(self):
        """F3: the word selected in the original or, if none, the text of the row."""
        t = self.original_edit.textCursor().selectedText() or (self.current.original if self.current else "")
        self.database(t if "\n" not in t and len(t) < 120 else "")

    def online(self, selected_only=False):
        self.commit_text()
        OnlineDialog(self, selected_only).exec()

    def check(self):
        self.commit_text()
        ChecksDialog(self).exec()

    def replace(self):
        self.commit_text()
        ReplaceDialog(self).exec()

    def database(self, search="", parent=None):
        DatabasesDialog(self, search, parent).exec()
        if self.project:
            self.update_suggestions()

    def import_file(self):
        self.commit_text()
        f = QFileDialog.getOpenFileName(self, T("i_pick"), self.pref.value("folder", ""), self._open_filter(True))[0]
        if not f:
            return
        p = self.project

        def finished(v):
            empty_ids = {id(r) for r in p.rows if not r.translation}
            changed = {k: ("cmp_original", what_changed(one_line(o), one_line(by_id[k].original))) for k, (o, _) in p.previous.items()
                       if k in empty_ids} if (by_id := {id(r): r for r in p.rows} if p.previous else {}) else {}
            if v or changed:
                ImportDialog(self, v, changed, "file:" + os.path.basename(f)).exec()
            else:
                QMessageBox.information(self, T("i_title"), T("i_none"))
        self.run_task(T("opening", name=os.path.basename(f)), self.reader_for(f), finished)

    def reader_for(self, f):
        """The task, for run_task, that gives [(row, translation, state)] taken from another file."""
        p, languages = self.project, self.languages

        def work(_):
            v = p.from_csv(f) if f.lower().endswith(".csv") else p.from_xml(f) if f.lower().endswith(".xml") and exchange.xml_kind(f) \
                else p.take_from(self._read_other(f, languages))
            return [x for x in v if (x[0].translation, x[0].state) != x[1:]]
        return work

    def _read_other(self, f, languages):
        """Another translation file. A plugin here is already translated: read in the target language."""
        if f.lower().endswith(PLUGIN_EXTENSIONS):
            try:
                return Project.open(f, languages[1:] * 2)
            except UnicodeError:
                pass
        return self.read_file(f, languages)

    def compare(self):
        self.commit_text()
        f = QFileDialog.getOpenFileName(self, T("cmp_pick"), self.pref.value("folder", ""), self._open_filter())[0]
        if not f:
            return
        p, languages, name = self.project, self.languages, os.path.basename(f)

        def finished(d):
            if d:
                self.show_only(d, T("cmp_found", name=name, n=format_number(len(d))))
            else:
                QMessageBox.information(self, APP_NAME, T("cmp_none", name=name))
        self.run_task(T("comparing"), lambda _: p.compare(self.read_file(f, languages)), finished)

    def show_settings(self):
        while SettingsDialog(self).exec() == 2:  # 2: the language changed, the dialog reopens translated
            pass

    def show_guide(self):
        GuideDialog(self).exec()

    def show_about(self):
        QMessageBox.about(self, T("about"), "<h3>%s %s</h3><p>%s</p><p><a href='https://github.com/%s'>github.com/%s</a><br>"
                          "Mozilla Public License 2.0 · Qt, PySide6 (LGPL v3) · xTranslator (MPL 2.0)</p>" %
                          (APP_NAME, VERSION, T("about_text"), updates.REPOSITORY, updates.REPOSITORY))

    # ---- rules
    def all_rules(self):
        try:
            with open(os.path.join(DATA, "rules.json"), encoding="utf-8") as f:
                return json.load(f).get("-".join(self.languages), [])
        except (OSError, ValueError):
            return []

    def rules(self):
        return [(o, t) for o, t, enabled in self.all_rules() if enabled]

    def save_rules(self, rules):
        path = os.path.join(DATA, "rules.json")
        try:
            with open(path, encoding="utf-8") as f:
                all_rules = json.load(f)
        except (OSError, ValueError):
            all_rules = {}
        all_rules["-".join(self.languages)] = rules
        eet.write_safely(path, json.dumps(all_rules, ensure_ascii=False, indent=1).encode())

    # ---- events
    def _leave_all(self):
        for n, x in enumerate(self.tabs):
            if x is self.tab or x.project.modified or x.autosaved:
                self.tab_bar.setCurrentIndex(n)
                if not self.leave():
                    for y in self.tabs:  # the user stays: what was going to be discarded is autosaved again
                        y.needs_autosave = y.project.modified
                    return False
        return True

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        f = [x for x in (u.toLocalFile() for u in e.mimeData().urls()) if os.path.isfile(x)]
        if f:
            QTimer.singleShot(0, lambda: self.open(f))

    def closeEvent(self, e):
        if self.worker or not self._leave_all():
            e.ignore()
            return
        self.pref.setValue("window", self.saveGeometry())
        e.accept()
        self.tabs = []  # from here on the undo stacks must not touch the window


def main():
    move_old_folder()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")
    try:
        f = MainWindow()
    except OSError as e:
        language.set_current(migration.interface_language(QSettings(os.path.join(DATA, "settings.ini"), QSettings.Format.IniFormat)))
        QMessageBox.critical(None, APP_NAME, "%s\n\n%s" % (T("data_failed"), e))
        return 1
    f.show()
    QTimer.singleShot(0, f.show_skipped_databases)
    QTimer.singleShot(2000, f.look_for_updates)
    if file := [x for x in sys.argv[1:] if os.path.isfile(x)]:
        QTimer.singleShot(0, lambda: f.open(file))
    return app.exec()
