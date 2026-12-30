"""Converts the data folder of 0.8.0 and earlier versions, which used Italian names, to format 2.

The version is written last, so an interrupted conversion is resumed at the next start. Every step recognises what is
already converted:
1. a dated copy of the small files;
2. settings.ini, replaced in one step by QSettings;
3. each .db file, in a transaction of its own that also sets its user_version;
4. databases.json, replaced in one step.
A .db file that is locked or damaged is left as it is, for the next start, and does not stop the others.
"""
import contextlib
import errno
import glob
import json
import msvcrt
import os
import shutil
import sqlite3
import stat
import time

from PySide6.QtCore import QSettings

from . import database
from .eet import write_safely
from .games import GAMES

FORMAT = 2
VERSION_KEY = "data_format"
BACKUP = "before-data-format-2"
SETTINGS = {
    "lingua": "language", "da": "source", "a": "target", "finestra": "window", "cartella": "folder", "recenti": "recent",
    "insieme": "group_identical", "novita": "check_updates", "impara": "learn", "database": "database_folder",
    "cartella_eet4": "eet4_folder", "online_scheda": "online_page", "assistenti": "assistants", "tema": "theme",
    "carattere": "font", "grandezza": "text_size", "righe": "row_height", "nomi_attrezzi": "tool_labels",
    "pannello_consigli": "suggestions_panel", "colonna_fonte": "origin_column", "colore_fondo": "colour_background",
    "colore_accento": "colour_accent", "colore_bianca": "colour_empty", "colore_arancione": "colour_translated",
    "colore_verde": "colour_validated", "colore_sospetta": "colour_suspect", "auto_uguali": "auto_identical",
    "auto_numeri": "auto_numbers", "auto_punti": "auto_punctuation", "auto_schemi": "auto_patterns",
    "auto_altri": "auto_other_games", "auto_regole": "auto_rules"}
ENTRY = {"nome": "name", "gioco": "game", "da": "source", "a": "target", "attivo": "enabled", "personale": "personal"}
COLUMNS = {"originale": "original", "traduzione": "translation", "chiave": "match_key", "tipo": "type", "campo": "field",
           "volte": "uses"}
# games that 0.8.0 did not support: a database made from one of their .eet files kept the name written in the file
GAME_IDS = {GAMES[k].eet_name: k for k in ("oblivion", "morrowind")}


def run(data, pref, progress=lambda name="": None):
    """Converts the folder if needed. -> ids of the databases that cannot be used in this session.

    Raises OSError if the settings or the list of databases cannot be converted: the program must not start then, since
    it would write new settings next to the old ones. progress(name) is called at each database and, without a name,
    again and again while the work goes on."""
    databases = os.path.join(data, "databases")
    if _is_current(databases, pref):
        return set()
    with _lock(os.path.join(data, "migration.lock"), progress):
        pref.sync()  # another window may have done the work while this one was waiting
        if _is_current(databases, pref):
            return set()
        entries = _read_entries(databases)
        names = {v.get("id"): v.get("nome") or v.get("name") for v in entries or () if isinstance(v, dict)}
        files = [f for f in sorted(glob.glob(os.path.join(glob.escape(databases), "*.db"))) if not _is_converted(f)]
        if files or _old_entries(entries) or any(pref.contains(k) for k in SETTINGS):
            _back_up(data)
        _convert_settings(pref)
        failed = set()
        for f in files:
            id = os.path.splitext(os.path.basename(f))[0]
            progress(names.get(id) or id)
            if not _convert_database(f, progress):
                failed.add(id)
        if entries is not None:
            failed &= set(names)  # a file that is not in the list is never used
        if _old_entries(entries):
            converted = [_convert_entry(v) if isinstance(v, dict) else v for v in entries]
            path = os.path.join(databases, "databases.json")
            _allow_writing(path)
            write_safely(path, json.dumps(converted, ensure_ascii=False, indent=1).encode())
        if not failed and entries is not None:
            pref.setValue(VERSION_KEY, FORMAT)
            _sync(pref)
        return failed


def interface_language(pref):
    """Of settings that may not be converted yet."""
    return pref.value("language") or pref.value("lingua") or "en"


def _is_current(databases, pref):
    """An old version (0.8.0 or earlier), started after the conversion, may have added its own settings and databases."""
    if int(pref.value(VERSION_KEY) or 0) < FORMAT or any(pref.contains(k) and not pref.contains(v) for k, v in SETTINGS.items()):
        return False
    try:
        return not _old_entries(_read_entries(databases))
    except OSError:
        return True


@contextlib.contextmanager
def _lock(path, progress):
    """One process at a time. Windows releases the lock even if the process that holds it crashes."""
    with open(path, "a+b") as f:
        while True:
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                progress()
                time.sleep(0.1)
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    with contextlib.suppress(OSError):  # another process is waiting for it
        os.remove(path)


def _back_up(data):
    if glob.glob(os.path.join(glob.escape(data), BACKUP + "-*")):
        return
    unfinished = os.path.join(data, BACKUP + ".partial")
    for pattern in ("settings.ini", "databases/databases.json", "*.json", "glossaries/*.json", "origins/*.json"):
        for f in glob.glob(os.path.join(glob.escape(data), pattern)):
            copy = os.path.join(unfinished, os.path.relpath(f, data))
            # only the first two are about to change: without a copy of the others the conversion goes on
            with contextlib.suppress(*(OSError,) if "*" in pattern else ()):
                os.makedirs(os.path.dirname(copy), exist_ok=True)
                _allow_writing(copy)
                shutil.copy2(f, copy)
    if os.path.isdir(unfinished):
        os.rename(unfinished, os.path.join(data, "%s-%s" % (BACKUP, time.strftime("%Y%m%d-%H%M%S"))))


def _allow_writing(path):
    """Clears the read-only attribute, which files copied from a backup may have."""
    with contextlib.suppress(OSError):
        os.chmod(path, stat.S_IREAD | stat.S_IWRITE)


def _sync(pref):
    pref.sync()
    # pref goes on reporting a damaged line found while reading, even though writing has just removed it
    written = QSettings(pref.fileName(), QSettings.Format.IniFormat)
    written.sync()
    if written.status() == QSettings.Status.AccessError:
        raise PermissionError(errno.EACCES, "Cannot write", pref.fileName())


def _convert_settings(pref):
    _allow_writing(pref.fileName())
    for old, new in SETTINGS.items():
        if pref.contains(old) and not pref.contains(new):
            pref.setValue(new, pref.value(old))
            pref.remove(old)
    _sync(pref)


def _read_entries(databases):
    """The list in databases.json; [] without the file, None if it is damaged."""
    try:
        with open(os.path.join(databases, "databases.json"), encoding="utf-8") as f:
            entries = json.load(f)
        return entries if isinstance(entries, list) else None
    except FileNotFoundError:
        return []
    except ValueError:
        return None


def _old_entries(entries):
    return any(old in v and new not in v for v in entries or () if isinstance(v, dict) for old, new in ENTRY.items())


def _convert_entry(v):
    out = {ENTRY[k] if k in ENTRY and ENTRY[k] not in v else k: x for k, x in v.items()}
    return out | {"game": GAME_IDS.get(out.get("game"), out.get("game", ""))}


def _is_converted(path):
    c = None
    try:
        c = sqlite3.connect(path, timeout=3)
        return c.execute("PRAGMA user_version").fetchone()[0] >= database.DB_VERSION
    except sqlite3.Error:
        return False
    finally:
        if c:
            c.close()


def _convert_database(path, progress):
    """True if the file is now in the new format; if anything goes wrong it is rolled back and stays as it was."""
    c = None
    _allow_writing(path)
    try:
        c = sqlite3.connect(path, timeout=3, isolation_level=None)
        c.set_progress_handler(progress, 100_000)
        c.execute("BEGIN IMMEDIATE")
        # the full-text table and the triggers name the old table, so they go first and are made again
        for x in ("TRIGGER IF EXISTS v_d", "TRIGGER IF EXISTS v_i", "INDEX IF EXISTS per_chiave", "TABLE IF EXISTS parole"):
            c.execute("DROP " + x)
        c.execute("ALTER TABLE voci RENAME TO entries")
        for old, new in COLUMNS.items():
            c.execute("ALTER TABLE entries RENAME COLUMN %s TO %s" % (old, new))
        c.execute(database.WORDS)
        c.execute("INSERT INTO words(words) VALUES('rebuild')")
        for x in (database.INDEX, database.ON_DELETE, database.ON_INSERT):
            c.execute(x)
        c.execute("PRAGMA user_version=%d" % database.DB_VERSION)
        c.execute("COMMIT")
        return True
    except sqlite3.Error:
        return False
    finally:
        if c:
            c.close()  # rolls back what was not committed
