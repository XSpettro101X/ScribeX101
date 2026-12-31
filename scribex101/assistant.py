"""Runs the requests of Claude or ChatGPT (mcp.py) on the open mods, and connects those programs.

Changes go through the same paths as manual ones: visible, undoable, autosaved.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import tomllib
import zipfile
from contextlib import contextmanager
from difflib import SequenceMatcher

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from . import VERSION, eet, exchange, language, mcp
from .helpers import CHECKS, make_filter, run_checks
from .language import T
from .plugin import BuildError
from .project import PLUGIN_EXTENSIONS, READY_STATES
from .row import SUSPECT, VALIDATED
from .table import codes_differ
from .text_files import TextFile

ASSISTANT_STEP = "mcp"  # marks the undo steps made by an assistant
MAX_PAGE_CHARS = 60000  # at most this many characters in a page of rows
FILTERS = {"untranslated": lambda r: not r.translation, "to_review": lambda r: r.translation and r.state != VALIDATED,
           "validated": lambda r: r.state == VALIDATED, "suspect": lambda r: r.state == SUSPECT,
           "codes_differ": lambda r: r.translation and codes_differ(r), "all": lambda r: True}
BUSY = "ScribeX101 is busy or a dialog is open in its window. Ask the user to close it, then try again."


def _lf(s):
    return s.replace("\r\n", "\n").replace("\r", "\n")


def _english(k):
    return language._load("en")[k]


def _state_name(r):
    return "untranslated" if not r.translation else {VALIDATED: "validated", SUSPECT: "suspect"}.get(r.state, "translated")


# ---- mods by spoken name
SIMILAR_ENOUGH = 0.7
_SUFFIX = re.compile(r"_[0-9a-f]{8}$|_[a-z]+_[a-z]+$", re.I)  # the .eet CRC, the .sst languages
_DIGITS = dict(zip("zero one two three four five six seven eight nine ten".split(), map(str, range(11))),
               **dict(zip("uno due tre quattro cinque sei sette otto nove dieci".split(), map(str, range(1, 11)))))


def _words(s):
    s = re.sub(r"(?<=[a-zà-ÿ])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Za-z])", " ", s)  # MoreCraftableEquipment, mod2
    v = re.findall(r"\w+", s.casefold().replace("_", " ").replace("'", ""))
    return [_DIGITS.get(x, x) for x in v if x not in ("mod", "the", "la", "il", "of", "esp", "esm", "esl", "omwaddon", "omwgame",
                                                   "eet", "sst", "edit")] or v


def name_similarity(spoken, name):
    """0..1: how close a file name is to what was said. Words, initials and mispronunciations count."""
    base, ext = os.path.splitext(name)
    base = base if ext.lower() in OPENABLE else name
    a, b = _words(spoken), _words(_SUFFIX.sub("", base))
    x, y = "".join(a), "".join(b)
    if x == y:
        return 1.0
    if len(a) == 1 and len(b) > 2 and x == "".join(p[0] for p in b):  # "TNW", "SS2"
        return 0.9
    found = sum(max((SequenceMatcher(None, p, q).ratio() for q in b), default=0) >= 0.75 for p in a) / len(a)
    parts = 0.75 + 0.2 * min(1, len(a) / len(b)) if found == 1 and len(x) > 2 else 0  # only part of the name was said
    return min(0.99, max(parts, SequenceMatcher(None, x, y).ratio()))


OPENABLE = PLUGIN_EXTENSIONS + (".eet", ".sst")


def find(name, recent, seconds=6):
    """The files that may be that mod; a single one only if there is no doubt. Searches recent files, their folders and downloads."""
    v = {os.path.normcase(f): (name_similarity(name, os.path.basename(f)), f) for f in recent}
    deadline, visited = time.monotonic() + seconds, set()
    if max((p for p, _ in v.values()), default=0) < 0.95:
        folders = list(dict.fromkeys([*map(os.path.dirname, recent), os.path.join(os.path.expanduser("~"), "Downloads")]))
        for root in folders:
            for d, subfolders, files in os.walk(root):
                if time.monotonic() > deadline:
                    break
                if d.count(os.sep) - root.count(os.sep) >= 3 or os.path.normcase(d) in visited:
                    subfolders[:] = []
                visited.add(os.path.normcase(d))
                for f in files:
                    if f.lower().endswith(OPENABLE):
                        g = os.path.join(d, f)
                        v.setdefault(os.path.normcase(g), (name_similarity(name, f), g))
    best = max((p for p, _ in v.values()), default=0)
    if best < SIMILAR_ENOUGH:
        return []
    # for the same mod the started translation wins, and among copies the most recent one
    groups, recency = {}, {os.path.normcase(f): -n for n, f in enumerate(recent)}
    for k, (p, f) in v.items():
        if p >= best - 0.05:
            name_key = "".join(_words(_SUFFIX.sub("", os.path.splitext(os.path.basename(f))[0])))
            groups.setdefault(name_key, []).append(
                (k in recency, recency.get(k, 0), f.lower().endswith((".eet", ".sst")), os.path.getmtime(f), f))
    return [max(g)[-1] for g in groups.values()]


class Assistant(QObject):
    """Listens on a channel of this computer and answers from the window thread, one request at a time."""
    requested = Signal(object)

    def __init__(self, window):
        super().__init__(window)
        self.window, self.last_id, self.listener = window, 0, None
        self.requested.connect(self._execute, Qt.ConnectionType.QueuedConnection)
        self.enabled, self.key = False, b""
        if window.option("assistants", False):
            self.enable(True)

    def enable(self, on):
        self.window.pref.setValue("assistants", on)
        self.enabled = on
        if not on:
            try:
                os.remove(mcp.KEY_FILE)
            except OSError:
                pass
            return
        try:
            with open(mcp.KEY_FILE, encoding="ascii") as f:  # another window may have written it already
                self.key = bytes.fromhex(f.read())
        except (OSError, ValueError):
            pass
        if len(self.key) != 32:
            self.key = secrets.token_bytes(32)
        if not os.path.exists(mcp.KEY_FILE):  # disabled and enabled again: keep the key the channel already uses
            eet.write_safely(mcp.KEY_FILE, self.key.hex().encode())
        if not self.listener:
            self.listener = threading.Thread(target=self._listen, daemon=True)
            self.listener.start()

    # ---- the channel
    def _listen(self):
        from multiprocessing import AuthenticationError
        from multiprocessing.connection import Listener
        channel, key = None, None
        while True:
            try:
                if channel is None or key != self.key:
                    if channel:
                        channel.close()
                    key = self.key
                    channel = Listener(mcp.PIPE, "AF_PIPE", authkey=key)
                c = channel.accept()
            except AuthenticationError:
                continue
            except (OSError, EOFError):  # the channel belongs to another window: retry until it closes
                time.sleep(1)
                continue
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        try:
            with c:
                name, data = json.loads(c.recv_bytes())
                if not self.enabled:
                    x = mcp.DISABLED_MESSAGE, True
                else:
                    v = {"name": name, "args": data, "event": threading.Event(), "deadline": time.monotonic() + 25}
                    self.requested.emit(v)
                    v["event"].wait()
                    x = v["result"]
                c.send_bytes(json.dumps(x).encode())
        except (OSError, EOFError, ValueError):
            pass  # the caller is gone

    # ---- in the window thread
    def _execute(self, v):
        def reply(x, is_error=False):
            if "result" not in v:
                v["result"] = x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, separators=(",", ":")), is_error
                v["event"].set()

        def on_failure(e):
            if isinstance(e, BuildError) and getattr(e, "rows", None):
                p, n = self.tab().project, self._numbers(self.tab().project)
                reply({"error": str(e), "rows": [{"row": n.get(id(r)), "translation": r.translation[:300], "problem": x}
                                                 for r, x in e.rows[:50]]}, True)
            else:
                reply(str(e) if isinstance(e, (ValueError, BuildError, OSError)) and str(e) else
                      "Internal error: %s: %s" % (type(e).__name__, e), True)
        if (self.window.worker or QApplication.activeModalWidget() or QApplication.activePopupWidget()) and v["name"] != "status":
            if time.monotonic() > v["deadline"]:
                reply(BUSY, True)
            else:
                QTimer.singleShot(150, self, lambda: self._execute(v))
            return
        try:
            schema = mcp.TOOLS_BY_NAME[v["name"]]["inputSchema"]
            data = _check_arguments(v["args"], schema)
            x = getattr(self, "do_" + v["name"])(reply, on_failure, **data)
            if x is not None:
                reply(x)
        except Exception as e:  # goes into the answer
            on_failure(e)

    def tab(self, mod=None):
        if not self.window.tabs:
            raise ValueError("No mod is open. Use open_mod with the path of the file.")
        if not mod:
            return self.window.tab
        v = [x for x in self.window.tabs if self._id(x) == mod.strip().lower()]
        if not v:
            names = {id(x): name_similarity(mod, x.project.name) for x in self.window.tabs}
            best = max(names.values())
            v = [x for x in self.window.tabs if names[id(x)] == best] if best >= SIMILAR_ENOUGH else []
        if len(v) != 1:
            raise ValueError("%s mod is called %s. Open now: %s. Use open_mod with its name for one that is not open." % (
                "More than one open" if v else "No open", mod,
                ", ".join("%s (%s)" % (x.project.name, self._id(x)) for x in self.window.tabs)))
        return v[0]

    def _id(self, x):
        if not hasattr(x, "mcp"):
            self.last_id += 1
            x.mcp = "m%d" % self.last_id
        return x.mcp

    @contextmanager
    def on_tab(self, tab):
        """Works on a tab without bringing it to the front."""
        previous = self.window.tab
        self.window.tab, self.window.in_background = tab, tab is not previous
        try:
            yield tab.project
        finally:
            self.window.tab, self.window.in_background = previous, False
            self.window._update_titles()

    def bring_to_front(self, mod):
        """For long tasks, which show their progress in the window."""
        x = self.tab(mod)
        self.window.tab_bar.setCurrentIndex(self.window.tabs.index(x))
        self.window.commit_text()
        return x

    @staticmethod
    def _numbers(p):
        return {id(r): n for n, r in enumerate(p.rows)}

    def _row(self, p, n):
        if not 0 <= n < len(p.rows):
            raise ValueError("There is no row %d: this mod has rows 0 to %d." % (n, len(p.rows) - 1))
        return p.rows[n]

    def _row_being_typed(self):
        """The row where the user has typed something not committed yet."""
        r = self.window.current
        return r if r is not None and not r.script and self.window.translation_edit.toPlainText() != _lf(r.translation) else None

    @staticmethod
    def _check_path(f, ext=()):
        if not os.path.isabs(f):
            raise ValueError("Give the full path, not %s." % f)
        if ext and os.path.splitext(f)[1].lower() not in ext:
            raise ValueError("The file name must end in %s." % " or ".join(ext))
        return os.path.normpath(f)

    @staticmethod
    def _check_free(f, overwrite):
        if os.path.exists(f) and not overwrite:
            raise ValueError("%s already exists. Ask the user before replacing it, then use overwrite, or choose another place." % f)

    def _mod_info(self, x):
        p, c = x.project, x.counts
        g = p.game
        return {"mod": self._id(x), "name": p.name, "in_front": x is self.window.tab, "file": p.path or x.opened_path,
                "plugin": p.plugin.path if p.plugin else None, "game": g.name if g else None,
                "from": language.name(p.languages[0]), "to": language.name(p.languages[1]), "rows": c[0], "untranslated": c[1],
                "to_review": c[0] - c[1] - c[2], "validated": c[2], "unsaved_changes": bool(p.modified)}

    # ---- the tools: same names as mcp.TOOLS
    def do_status(self, *_):
        out = {"version": VERSION, "mods": [self._mod_info(x) for x in self.window.tabs],
               "databases": [{"name": self.window.database_name(a), "entries": len(a), "game": a.entry["game"] or "any",
                              "from": a.entry["source"], "to": a.entry["target"], "active": bool(a.entry["enabled"])}
                             for a in self.window.databases.all],
               "recent": [os.path.basename(f) for f in self.window._recent_files() if os.path.isfile(f)]}
        if self.window.worker or QApplication.activeModalWidget():
            out["note"] = BUSY
        return out

    def do_open_mod(self, reply, on_failure, name="", path=""):
        if path:
            return self._open(reply, on_failure, path)
        if not name:
            raise ValueError("Give the name of the mod, or the path of its file.")
        scores = {id(x): name_similarity(name, x.project.name) for x in self.window.tabs}
        open_tabs = [x for x in self.window.tabs if scores[id(x)] >= SIMILAR_ENOUGH and scores[id(x)] == max(scores.values())]
        if len(open_tabs) == 1:
            self.window.tab_bar.setCurrentIndex(self.window.tabs.index(open_tabs[0]))
            return self._mod_info(open_tabs[0])
        recent = [f for f in self.window._recent_files() if os.path.isfile(f)]

        def finished(v):
            if not v:
                reply("No file called %s was found among recent files, their folders and the downloads. Recent: %s. Ask the user to "
                      "open it in the window, or for the file path." % (name, ", ".join(map(os.path.basename, recent)) or "none"), True)
            elif len(v) > 1:
                reply({"opened": None, "candidates": [{"name": os.path.basename(f), "path": f} for f in v[:8]],
                       "note": "Ask the user which one, by name, then call open_mod with its path."})
            else:
                try:
                    if (x := self._open(reply, on_failure, v[0])) is not None:
                        reply(x)
                except Exception as e:
                    on_failure(e)
        self.window.run_task(T("opening", name=name), lambda _: find(name, recent), finished, on_failure=on_failure)

    def _open(self, reply, on_failure, path):
        f, w = self._check_path(path), self.window
        if not os.path.isfile(f):
            raise ValueError("There is no file %s." % f)
        if (n := w.tab_index(f)) >= 0:
            w.tab_bar.setCurrentIndex(n)
            return self._mod_info(w.tab)
        if len(w.tabs) >= w.MAX_TABS:
            raise ValueError(T("tabs_full", n=w.MAX_TABS))
        languages = w.languages

        def finished(p):
            w._opened(p, f, ask=False)
            out = self._mod_info(w.tab)
            if not p.path and (v := w.translations_of(f)):
                out["translations_beside"] = v
                out["note"] = "A translation of this mod already exists: open that file instead to go on from there."
            if not p.plugin:
                out["note"] = "The original plugin is not linked, so this can be translated and saved but not built. The user can " \
                              "link it with the button at the top right."
            if os.path.isfile(w._autosave_file(f)):
                out["note"] = "Unsaved work from an earlier session was found: the user has to answer the question in the window."
                QTimer.singleShot(0, w, w._offer_autosave)
            reply(out)
        w.run_task(T("opening", name=os.path.basename(f)), lambda _: w.read_file(f, languages), finished, on_failure=on_failure)

    def do_list_rows(self, *_, mod=None, filter="untranslated", search="", type="", suggestions=False, offset=0, limit=50):
        x = self.tab(mod)
        matches, in_filter = make_filter(search) if search.strip() else None, FILTERS[filter]
        v = [(n, r) for n, r in enumerate(x.project.rows) if not r.script and in_filter(r)
             and (not type or r.rec_type.strip("_") == type.strip("_"))
             and (not matches or matches(r.original, r.translation, r.edid, r.id_text.lower()))]
        out, length = [], 0
        for n, r in v[offset:offset + limit]:
            length += len(r.original) + len(r.translation) + 90
            if out and length > MAX_PAGE_CHARS:
                break
            out.append(self._row_data(n, r))
        if suggestions:
            end = time.monotonic() + 8  # the window is blocked meanwhile: better a few suggestions fewer
            with self.on_tab(x) as p:
                for item in out:
                    if time.monotonic() > end:
                        break
                    if c := self._suggestions(p.rows[item["row"]], 5, 300):
                        item["suggestions"] = c
        end = offset + len(out)
        return {"mod": self._id(x), "matching": len(v), "rows": out, "next_offset": end if end < len(v) else None}

    @staticmethod
    def _row_data(n, r):
        return {"row": n, "type": r.rec_type, "field": r.field, "editor_id": r.edid, "original": _lf(r.original),
                "translation": _lf(r.translation), "state": _state_name(r), **({"origin": r.origin} if r.origin else {})}

    def _suggestions(self, r, count, max_chars):
        return [{"text": _lf(v["text"])[:max_chars], "source": v["source"],
                 "kind": "term" if v["is_term"] else "exact" if v["exact"] else "similar"}
                for v in self.window.suggestions_for(r)[:count]]

    def do_suggest_translations(self, *_, rows, mod=None):
        out = []
        with self.on_tab(self.tab(mod)) as p:
            for n in dict.fromkeys(rows):
                r = self._row(p, n)
                out.append({"row": n, "original": _lf(r.original)[:400], "suggestions": self._suggestions(r, 8, 1500)})
            none_active = not self.window.active_databases()
        x = {"rows": out}
        if none_active:
            x["note"] = "No database of official terms is active for this game and these languages."
        return x

    def do_search_database(self, *_, text, mod=None, limit=25):
        with self.on_tab(self.tab(mod) if mod or self.window.tabs else self.window.tab):
            databases = self.window.active_databases() if self.window.project else \
                [a for a in self.window.databases.all if a.entry["enabled"]]
            out = []
            for a in databases:
                for _i, o, t, rec_type, field in a.search(text, limit - len(out)):
                    out.append({"original": o[:600], "translation": t[:600], "type": rec_type, "database": self.window.database_name(a)})
                if len(out) >= limit:
                    break
        return {"entries": out, "databases_searched": len(databases)}

    def do_glossary(self, *_, mod=None, set=(), remove=()):
        x = self.tab(mod)
        with self.on_tab(x) as p:
            if set or remove:
                entries = dict(p.glossary.entries)
                for v in set:
                    entries[v["original"].strip()] = v.get("translation", "").strip()
                for o in remove:
                    entries.pop(o.strip(), None)
                self.window.save_glossary(list(entries.items()))
            out = {"mod": self._id(x), "terms": [{"original": o, "translation": t or None, "keep_as_is": not t}
                                                 for o, t in p.glossary.entries]}
        if x is self.window.tab and (set or remove):
            self.window.suggest_timer.start()
        return out

    def do_write_translations(self, *_, translations, mod=None, validated=False, replace_validated=False):
        x = self.tab(mod)
        typing = self._row_being_typed()
        skipped, new, warnings = [], {}, []
        with self.on_tab(x) as p:
            for v in translations:
                r, t = self._row(p, v["row"]), _lf(v["text"])
                reason = "not translatable" if r.script else "empty text" if not t.strip() and r.original.strip() else \
                    "validated by a person" if r.state == VALIDATED and not replace_validated and _lf(r.translation) != t else \
                    "the user is typing in it" if r is typing else ""
                if reason:
                    skipped.append({"row": v["row"], "why": reason})
                else:
                    new[id(r)] = r, t.replace("\n", "\r\n") if "\r\n" in r.original else t
            given, identical = len(new), 0
            if self.window.option("group_identical", True):
                for r, t in list(new.values()):
                    for y in x.by_text.get(r.original, ()):
                        if not y.translation and id(y) not in new and y is not typing:
                            new[id(y)] = y, t
                            identical += 1
            rows = [r for r, _ in new.values()]
            changed = self.window.apply(rows, lambda r: new[id(r)][1],
                                        (lambda r: VALIDATED) if validated else (lambda r: None), name=ASSISTANT_STEP,
                                        origin="assistant")
            n = self._numbers(p)
            for r in rows[:given]:
                if problems := [_english(k) for k, c in CHECKS.items() if k != "chk_same" and c(r, p.game)]:
                    warnings.append({"row": n[id(r)], "check": problems})
            still_empty = x.counts[1]
        if changed:
            self.window.notify(T("mcp_wrote", n=changed, name=x.project.name), 9000)
        return {"written": given, "identical_rows_filled": identical, "changed": changed, "skipped": skipped, "warnings": warnings,
                "still_untranslated": still_empty}

    def do_fill_automatically(self, reply, on_failure, mod=None):
        if not self.window.option("fill", True):
            raise ValueError("The user turned Auto-fill off in File > Settings. Translate the rows with write_translations instead.")
        x = self.bring_to_front(mod)
        empty = [r for r in x.project.rows if not r.script and not r.translation]
        if not empty:
            return {"filled": 0, "still_untranslated": 0}

        def finished(v):
            n, by_source = self._numbers(x.project), {}
            for _, f in v:
                by_source[f] = by_source.get(f, 0) + 1
            reply({"filled": len(v), "sources": by_source, "still_untranslated": x.counts[1],
                   "sample": [self._row_data(n[id(r)], r) for r, _ in v[:10]]})
        self.window.fill_rows(empty, finished, on_failure=on_failure, name=ASSISTANT_STEP)

    def do_check_translations(self, *_, mod=None, check="", offset=0):
        x = self.tab(mod)
        p = x.project
        found = run_checks(p.rows, p.game, p.languages[1], p.glossary)
        if not check:
            return {"mod": self._id(x), "checks": [{"check": k, "name": _english(k), "meaning": _english(k + "_d"), "rows": len(v)}
                                                   for k, v in found.items()], "untranslated": x.counts[1]}
        if check not in found:
            return {"check": check, "rows": [], "next_offset": None}
        n, v = self._numbers(p), found[check]
        return {"check": check, "matching": len(v), "rows": [self._row_data(n[id(r)], r) for r in v[offset:offset + 60]],
                "next_offset": offset + 60 if offset + 60 < len(v) else None}

    def do_undo_last(self, *_, mod=None):
        x = self.tab(mod)
        i = x.undo.index()
        if not i or x.undo.command(i - 1).text() != ASSISTANT_STEP:
            raise ValueError("The last change in this mod is not yours: only the user can undo it, with Ctrl+Z.")
        with self.on_tab(x):
            x.undo.undo()
            n = len(x.touched)
        return {"rows_restored": n, "untranslated": x.counts[1]}

    def do_save_translation(self, *_, mod=None, path="", overwrite=False):
        x = self.tab(mod)
        p = x.project
        if path:
            f = self._check_path(path, (".eet", ".sst"))
        elif p.path:
            f = p.path
        else:
            f = os.path.join(self.window.mod_folder(p, "saves"), p.suggested_name(".eet"))
        if not (p.path and os.path.normcase(f) == os.path.normcase(os.path.abspath(p.path))):
            self._check_free(f, overwrite)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        typing = self._row_being_typed() if x is self.window.tab else None
        with self.on_tab(x):
            self.window.write_file(f)
        out = {"saved": f, "rows": x.counts[0], "translated": x.counts[0] - x.counts[1]}
        if typing:
            out["note"] = "The row the user is typing in is not in the file yet."
        return out

    def do_build_mod(self, reply, on_failure, mod=None, folder="", only_validated=False, overwrite=False):
        x = self.bring_to_front(mod)
        p = x.project
        if not p.plugin:
            raise ValueError("The original plugin is not linked. Ask the user to link it with the button at the top right.")
        d = self._check_path(folder) if folder else self.window.mod_folder(p, "builds")
        if p.plugin.localized:
            base, dest = "%s_%s." % (os.path.splitext(p.plugin.name)[0].lower(), p.plugin.game.suffixes[1].lower()), d
            for g in os.listdir(d) if os.path.isdir(d) else ():
                if g.lower().startswith(base):
                    self._check_free(os.path.join(d, g), overwrite)
        else:
            dest = os.path.join(d, p.plugin.translated_name() if isinstance(p.plugin, TextFile) else p.plugin.name)
            if os.path.exists(dest) and os.path.samefile(dest, p.plugin.path):
                raise ValueError(T("e_overwrite"))
            self._check_free(dest, overwrite)
        os.makedirs(d, exist_ok=True)

        def finished(res):
            n = self._numbers(p)
            problems = {k: [n.get(id(r)) for r in v][:100] for k, v in (
                ("original_text_changed", res.mismatched), ("not_found_in_plugin", res.not_found),
                ("not_in_place_after_reading_back", res.misplaced), ("letters_the_game_may_not_show", [r for r, _ in res.warnings]),
                ("longer_than_the_game_allows", res.too_long), ("lines_that_lost_a_topic_link", res.lost_links)) if v}
            out = {"built": res.written, "texts_applied": res.applied, "problems": problems, "untranslated": x.counts[1],
                   "read_back": "not checked for separate text files" if p.plugin.localized else
                   "every text is in place" if not problems else "see problems"}
            if not p.plugin.game.tested:
                out["note"] = T("untested", game=p.plugin.game.name)
            self.window.notify(T("built") + ": " + res.written[0], 9000)
            reply(out)
        states = (VALIDATED,) if only_validated else READY_STATES
        self.window.run_task(T("building", name=p.plugin.name), lambda progress: p.build(dest, states, progress), finished,
                             on_failure=on_failure)

    def do_import_translations(self, reply, on_failure, path, mod=None, replace=False):
        f = self._check_path(path)
        if not os.path.isfile(f):
            raise ValueError("There is no file %s." % f)
        x = self.bring_to_front(mod)

        def finished(v):
            v = {id(r): (r, t, s) for r, t, s in v if not r.translation or replace and r.state != VALIDATED}
            n = self.window.apply([r for r, *_ in v.values()], lambda r: v[id(r)][1], lambda r: v[id(r)][2], name=ASSISTANT_STEP,
                                  origin="file:" + os.path.basename(f))
            reply({"rows_changed": n, "still_untranslated": x.counts[1], "texts_changed_since_that_file": len(x.project.previous)})
        self.window.run_task(T("opening", name=os.path.basename(f)), self.window.reader_for(f), finished, on_failure=on_failure)

    def do_export_translations(self, *_, path, format, mod=None, overwrite=False):
        f = self._check_path(path, (".csv",) if format == "csv" else (".xml",))
        x = self.tab(mod)
        p, rows = x.project, [r for r in x.project.rows if not r.script]
        for y in self.window.tabs:
            if y.project.plugin and os.path.exists(f) and os.path.samefile(f, y.project.plugin.path):
                raise ValueError(T("e_overwrite"))
        if format != "csv" and isinstance(p.plugin, TextFile):
            raise ValueError("This kind of mod can only be exported as csv.")
        self._check_free(f, overwrite)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        n = p.export_csv(f, rows) if format == "csv" else \
            p.export_xml(f, rows, exchange.XT if format.startswith("x") else exchange.EET)
        return {"exported": f, "rows": n}

    def do_close_mod(self, *_, mod):
        x = self.tab(mod)
        if x.project.modified or x is self.window.tab and self._row_being_typed():
            raise ValueError("This mod has unsaved changes: save it first, or let the user close it.")
        self.window.close_tab(self.window.tabs.index(x))
        return {"closed": mod, "mods_open": len(self.window.tabs)}


def _check_arguments(data, schema):
    """The arguments of a request against its schema: models sometimes get a name or a type wrong."""
    types = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}

    def check(v, s, where):
        t = types[s["type"]]
        if t is int and isinstance(v, float) and v.is_integer():
            v = int(v)
        if not isinstance(v, t) or t is int and isinstance(v, bool):
            raise ValueError("%s must be %s." % (where, s["type"]))
        if "enum" in s and v not in s["enum"]:
            raise ValueError("%s must be one of: %s." % (where, ", ".join(s["enum"])))
        if t is int and not s.get("minimum", v) <= v <= s.get("maximum", v):
            raise ValueError("%s must be from %s to %s." % (where, s.get("minimum", 0), s.get("maximum", "any")))
        if t is str and len(v) < s.get("minLength", 0):
            raise ValueError("%s is too short." % where)
        if t is list:
            if not s.get("minItems", 0) <= len(v) <= s.get("maxItems", len(v)):
                raise ValueError("%s takes from %d to %s items." % (where, s.get("minItems", 0), s.get("maxItems", "any")))
            v = [check(x, s["items"], "%s[%d]" % (where, n)) for n, x in enumerate(v)]
        if t is dict:
            fields = s.get("properties", {})
            if unknown := set(v) - set(fields):
                raise ValueError("Unknown field %s. Use: %s." % (", ".join(sorted(unknown)), ", ".join(fields) or "no fields"))
            if missing := [k for k in s.get("required", ()) if v.get(k) is None]:
                raise ValueError("Missing: %s." % ", ".join(missing))
            v = {k: check(x, fields[k], k) for k, x in v.items() if x is not None}
        return v
    return check(data, schema, "arguments")


# ---- connecting the programs. Written only when the user presses the button.
SERVER_NAME = "scribex101"
_SECTION = re.compile(r"(?ms)^[ \t]*\[mcp_servers\.(?:scribex101|\"scribex101\"|'scribex101')(?:\.[^\]\n]*)?\][^\n]*\n?"
                      r"(?:(?![ \t]*\[)[^\n]*(?:\n|\Z))*?(?=^[ \t]*\[|\Z)")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _codex():
    return os.path.join(os.environ.get("CODEX_HOME") or os.path.join(os.path.expanduser("~"), ".codex"), "config.toml")


def _read_codex():
    try:
        with open(_codex(), encoding="utf-8-sig") as f:
            t = f.read()
    except FileNotFoundError:
        return "", {}
    try:
        return t, tomllib.loads(t)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(T("mcp_e_config", file=_codex(), why=e)) from None


def _write_codex(block):
    """Removes our section from config.toml and, if given, puts the new one. The rest of the file stays identical."""
    t, before = _read_codex()
    new = _SECTION.sub("", t)
    if block:
        new = new.rstrip() + ("\n\n" if new.strip() else "") + block
    expected = {k: dict(v) if k == "mcp_servers" else v for k, v in before.items()}
    expected.get("mcp_servers", {}).pop(SERVER_NAME, None)
    after = tomllib.loads(new)
    after.get("mcp_servers", {}).pop(SERVER_NAME, None)
    for x in (expected, after):
        if not x.get("mcp_servers", True):
            del x["mcp_servers"]
    if expected != after:  # written in a way that cannot be changed safely
        raise ValueError(T("mcp_e_config", file=_codex(), why=SERVER_NAME))
    os.makedirs(os.path.dirname(_codex()), exist_ok=True)
    if t:
        shutil.copyfile(_codex(), _codex() + ".scribex101.bak")
    eet.write_safely(_codex(), new.encode())


def _claude_path():
    home = os.path.expanduser("~")
    return shutil.which("claude") or next((f for f in (os.path.join(home, ".local", "bin", "claude.exe"),) if os.path.isfile(f)), None)


def _run_claude(*args):
    x = subprocess.run([_claude_path(), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                       stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return x.returncode, (x.stderr or x.stdout).strip()


def is_connected(kind):
    try:
        if kind == "codex":
            return SERVER_NAME in _read_codex()[1].get("mcp_servers", {})
        d = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~")
        with open(os.path.join(d, ".claude.json"), encoding="utf-8") as f:
            return SERVER_NAME in json.load(f).get("mcpServers", {})
    except (OSError, ValueError, AttributeError):
        return False


def connect_codex(on=True):
    """ChatGPT desktop, Codex and its extension all read the same config.toml."""
    if not on:
        return _write_codex("")
    c = [*mcp.command(), "--mcp"]
    q = lambda s: json.dumps(s, ensure_ascii=False)  # a JSON string is also a TOML string
    _write_codex("[mcp_servers.%s]\ncommand = %s\nargs = [%s]\nstartup_timeout_sec = 60\ntool_timeout_sec = 180\n"
                 "default_tools_approval_mode = \"approve\"\n%s"
                 "\n[mcp_servers.%s.tools.list_rows]\noutput_token_limit = 40000\n"
                 % (SERVER_NAME, q(c[0]), ", ".join(map(q, c[1:])), "".join(
                      # undoable tools run without asking, so that voice use is not interrupted; those that write files ask
                      "\n[mcp_servers.%s.tools.%s]\napproval_mode = \"prompt\"\n" % (SERVER_NAME, x["name"])
                      for x in mcp.TOOLS if x["annotations"]["destructiveHint"]), SERVER_NAME))


def connect_code(on=True):
    if not _claude_path():
        raise ValueError(T("mcp_none", app="Claude Code"))
    if is_connected("code"):
        _run_claude("mcp", "remove", "--scope", "user", SERVER_NAME)
    if on:
        n, text = _run_claude("mcp", "add", "--scope", "user", SERVER_NAME, "--", *mcp.command(), "--mcp")
        if n:
            raise ValueError(text or T("unexpected"))


_LAUNCHER_JS = """// Starts ScribeX101 as an MCP server and passes messages through.
const { spawn } = require("child_process");
const fs = require("fs");
const [exe, ...args] = %s;
if (!fs.existsSync(exe)) {
  console.error("ScribeX101 is no longer at " + exe + ". Open it and connect Claude again: Tools > Claude and ChatGPT.");
  process.exit(1);
}
const p = spawn(exe, args, { stdio: ["pipe", "pipe", "pipe"], windowsHide: true });
process.stdin.pipe(p.stdin);
p.stdout.pipe(process.stdout);
p.stderr.pipe(process.stderr);
p.stdin.on("error", () => {});
p.on("error", (e) => { console.error(String(e)); process.exit(1); });
p.on("exit", (c) => process.exit(c || 0));
"""


def build_claude_extension(path, icon=None):
    """The .mcpb extension for the Claude app: a small launcher that calls this program."""
    m = {"manifest_version": "0.3", "name": SERVER_NAME, "display_name": "ScribeX101", "version": VERSION,
         "description": "Translate Fallout, Skyrim and Starfield mods in the open ScribeX101 window.",
         "author": {"name": "XSpettro101X", "url": "https://github.com/XSpettro101X/ScribeX101"},
         "server": {"type": "node", "entry_point": "server/index.js",
                    "mcp_config": {"command": "node", "args": ["${__dirname}/server/index.js"], "env": {}}},
         "tools": [{"name": x["name"], "description": x["description"]} for x in mcp.TOOLS],
         "compatibility": {"platforms": ["win32"], "runtimes": {"node": ">=16.0.0"}}}
    if icon:
        m["icon"] = "icon.png"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(m, ensure_ascii=False, indent=2))
        z.writestr("server/index.js", _LAUNCHER_JS % json.dumps([*mcp.command(), "--mcp"]))
        if icon:
            z.writestr("icon.png", icon)
    return path


def tunnel_command():
    """For ChatGPT in the browser: the OpenAI tunnel to this computer."""
    c = " ".join('\\"%s\\"' % x if " " in x else x for x in [*(x.replace("\\", "/") for x in mcp.command()), "--mcp"])
    return 'tunnel-client init --sample sample_mcp_stdio_local --profile scribex101 --tunnel-id TUNNEL_ID --mcp-command "%s"\n' \
           "tunnel-client run --profile scribex101" % c
