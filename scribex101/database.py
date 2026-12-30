"""Translation databases: one SQLite file each, plus the list with order and state."""
import csv
import difflib
import json
import os
import re
import sqlite3
import threading
import uuid

from . import eet, sst
from .games import GAMES
from .helpers import NUMBER, adapt, match_key
from .language import MOD_LANGUAGES, T
from .row import VALIDATED, Row

DB_VERSION = 2  # PRAGMA user_version; 0 is the format with Italian names, see migration.py
TABLE = """CREATE TABLE entries(id INTEGER PRIMARY KEY, original TEXT NOT NULL, translation TEXT NOT NULL, match_key TEXT NOT NULL,
 type TEXT NOT NULL DEFAULT '', field TEXT NOT NULL DEFAULT '', edid TEXT NOT NULL DEFAULT '', uses INTEGER NOT NULL DEFAULT 1,
 UNIQUE(original, translation))"""
WORDS = "CREATE VIRTUAL TABLE words USING fts5(original, content='entries', content_rowid='id', tokenize='unicode61')"
ON_DELETE = "CREATE TRIGGER entries_delete AFTER DELETE ON entries BEGIN " \
            "INSERT INTO words(words, rowid, original) VALUES('delete', old.id, old.original); END"
INDEX = "CREATE INDEX by_key ON entries(match_key)"
ON_INSERT = "CREATE TRIGGER entries_insert AFTER INSERT ON entries BEGIN " \
            "INSERT INTO words(rowid, original) VALUES (new.id, new.original); END"
_GAME_BY_NAME = (("fallout4", "fo4"), ("falloutnv", "fnv"), ("fallout3", "fnv"), ("skyrimse", "sse"), ("skyrim", "skyrim"),
                 ("starfield", "starfield"), ("fallout76", "fo76"), ("seventysix", "fo76"), ("oblivion", "oblivion"),
                 ("morrowind", "morrowind"))
_LANGUAGE_PAIR = r"_([A-Za-z]{2})[-_]([A-Za-z]{2})$"
_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
_STOP_WORDS = set("the and you for that with this are was have not but your from they what will can all his her its one out".split())


class Database:
    """An open database. Each thread has its own connection."""

    def __init__(self, entry, folder):
        self.entry, self.file = entry, os.path.join(folder, entry["id"] + ".db")
        self._local = threading.local()
        if not os.path.exists(self.file):
            self._conn.executescript(";".join((TABLE, WORDS, ON_DELETE, INDEX, ON_INSERT, "PRAGMA user_version=%d" % DB_VERSION)))

    name = property(lambda s: s.entry["name"])

    @property
    def _conn(self):
        if not hasattr(self._local, "c"):
            self._local.c = sqlite3.connect(self.file, timeout=10)
        return self._local.c

    def close(self):
        if hasattr(self._local, "c"):
            self._local.c.close()
            del self._local.c

    def __len__(self):
        return self._conn.execute("SELECT count(*) FROM entries").fetchone()[0]

    def add(self, pairs, replace=False):
        """pairs: (original, translation, type, field, edid). With replace, each original keeps only the last one."""
        pairs = [c for c in pairs if c[0].strip() and c[1].strip()]
        with self._conn as c:
            if replace:
                c.executemany("DELETE FROM entries WHERE original=?", [(x[0],) for x in pairs])
            c.executemany("INSERT INTO entries(original, translation, match_key, type, field, edid) VALUES (?,?,?,?,?,?) "
                          "ON CONFLICT(original, translation) DO UPDATE SET uses=uses+1",
                          [(o, t, match_key(o), a, b, e) for o, t, a, b, e in pairs])
        return len(pairs)

    def fill_new(self, pairs, progress=lambda x: None):
        """First fill of a new database: index and full-text table are built at the end, which is much faster."""
        pairs_seen = {}
        for o, t, *rest in pairs:
            if o.strip() and t.strip():
                v = pairs_seen.setdefault((o, t), [0, rest])
                v[0] += 1
        progress(0.3)
        c = self._conn
        c.executescript("PRAGMA synchronous=OFF; DROP TRIGGER entries_insert; DROP INDEX by_key;")
        with c:
            c.executemany("INSERT INTO entries(original, translation, match_key, type, field, edid, uses) VALUES (?,?,?,?,?,?,?)",
                          ((o, t, match_key(o), *r, n) for (o, t), (n, r) in pairs_seen.items()))
        progress(0.7)
        with c:
            c.execute("INSERT INTO words(words) VALUES('rebuild')")
        c.executescript(INDEX + ";" + ON_INSERT)
        c.execute("PRAGMA synchronous=FULL")
        progress(1)

    def exact_matches(self, text):
        """[(original, translation, type, field, uses)] with the same key: equal except for numbers and punctuation."""
        return self._conn.execute("SELECT original, translation, type, field, uses FROM entries WHERE match_key=? "
                                  "ORDER BY original=? DESC, uses DESC LIMIT 40", (match_key(text), text)).fetchall()

    def similar(self, text, count=5, threshold=0.62):
        """[(similarity, original, translation)]"""
        p = sorted({w.lower() for w in _WORD.findall(text) if len(w) > 2} - _STOP_WORDS, key=len, reverse=True)[:7]
        if not p:
            return []
        q = " OR ".join('"%s"' % w.replace('"', "") for w in p)
        length = len(text)
        rows = self._conn.execute("SELECT v.original, v.translation FROM words JOIN entries v ON v.id=words.rowid WHERE "
                                  "words MATCH ? AND length(v.original) BETWEEN ? AND ? ORDER BY rank LIMIT 60",
                                  ('original:(%s)' % q, length * 0.5, length * 2 + 4)).fetchall()
        m, out, seen = difflib.SequenceMatcher(None, "", text.casefold()), [], set()
        for o, t in rows:
            if (o, t) in seen or o == text:
                continue
            seen.add((o, t))
            m.set_seq1(o.casefold())
            if m.real_quick_ratio() >= threshold and m.quick_ratio() >= threshold and (x := m.ratio()) >= threshold:
                out.append((x, o, t))
        return sorted(out, reverse=True)[:count]

    def terms(self, text):
        """[(term, translation)]: capitalized names in the sentence that the database has as whole entries."""
        p = list(_WORD.finditer(text))[:60]
        out, taken = [], set()
        for n in (4, 3, 2, 1):
            for i in range(len(p) - n + 1):
                a, b = p[i].start(), p[i + n - 1].end()
                s = text[a:b]
                if s == text.strip() or not s[0].isupper() or not p[i + n - 1].group()[0].isupper() or \
                        (n == 1 and (i == 0 or len(s) < 4)) or taken & set(range(a, b)):
                    continue
                v = self._conn.execute("SELECT translation FROM entries WHERE match_key=? AND original=? COLLATE NOCASE "
                                       "ORDER BY uses DESC LIMIT 1", (match_key(s), s)).fetchone()
                if v:
                    out.append((s, v[0]))
                    taken |= set(range(a, b))
        return out

    def search(self, text="", count=500):
        """[(id, original, translation, type, field)]. "=text" looks for that exact text."""
        if text.startswith("=") and len(text) > 1:
            return self._conn.execute("SELECT id, original, translation, type, field FROM entries WHERE original LIKE ? ESCAPE '\\' "
                                      "LIMIT ?", (re.sub(r"([\\%_])", r"\\\1", text[1:].strip()), count)).fetchall()
        q = "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self._conn.execute("SELECT id, original, translation, type, field FROM entries WHERE original LIKE ? ESCAPE '\\' "
                                  "OR translation LIKE ? ESCAPE '\\' ORDER BY length(original), original LIMIT ?",
                                  (q, q, count)).fetchall()

    def edit(self, id, translation):
        with self._conn as c:
            o = c.execute("SELECT original FROM entries WHERE id=?", (id,)).fetchone()
            if o and c.execute("SELECT 1 FROM entries WHERE original=? AND translation=? AND id<>?",
                               (o[0], translation, id)).fetchone():
                c.execute("DELETE FROM entries WHERE id=?", (id,))  # it would become a duplicate
            else:
                c.execute("UPDATE entries SET translation=? WHERE id=?", (translation, id))

    def delete(self, ids):
        with self._conn as c:
            c.executemany("DELETE FROM entries WHERE id=?", [(i,) for i in ids])

    def export(self, path):
        rows = self._conn.execute("SELECT original, translation, type, field, edid FROM entries ORDER BY id").fetchall()
        if path.lower().endswith(".csv"):
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(("Original", "Translation", "Type", "Field", "EditorID"))
                w.writerows(rows)
        else:
            g = GAMES.get(self.entry["game"])
            eet.write(path, [Row(a or "GMST", 0, e, b or "FULL", 1, o, t, VALIDATED) for o, t, a, b, e in rows],
                      eet.EetFile(g.eet_name if g else ""))
        return len(rows)


def read_pairs(path):
    """The pairs of an .eet, .sst or .csv, and the game if the file tells it."""
    ext, game = os.path.splitext(path)[1].lower(), ""
    if ext == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
        first_line = text.split("\n", 1)[0]
        rows = list(csv.reader(text.splitlines(True), delimiter=max(",;\t", key=first_line.count)))
        header = [x.strip().lower() for x in rows[0]] if rows else []
        if "original" in header and "translation" in header:
            column_o, column_t, rows = header.index("original"), header.index("translation"), rows[1:]
        else:
            column_o, column_t = 0, 1
        return [(r[column_o], r[column_t], "", "", "") for r in rows if len(r) > max(column_o, column_t)], game
    if ext not in (".eet", ".sst"):
        raise ValueError(T("e_format", x=ext or os.path.basename(path)))
    header, rows = (sst if ext == ".sst" else eet).read(path)
    if ext == ".eet":
        game = next((i for i, g in GAMES.items() if g.eet_name == header.game), header.game)
        if header.game == "Fallout 3":
            game = "fnv"
    return [(r.original, r.translation, r.rec_type, r.field, r.edid) for r in rows
            if r.translation and not r.script and r.field != "SCDA"], game


class DatabaseList:
    """The user's databases. Their order is the precedence; the personal one receives the rows added by hand."""

    def __init__(self, folder, skip=()):
        """skip: ids of the databases that cannot be used now. They stay in databases.json, at their place."""
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self._json = os.path.join(folder, "databases.json")
        try:
            with open(self._json, encoding="utf-8") as f:
                entries = json.load(f)
        except (OSError, ValueError):
            entries = []
        self.skipped = [(n, v) for n, v in enumerate(entries) if v["id"] in skip]
        self.all = [Database(v, folder) for v in entries if v["id"] not in skip and os.path.exists(os.path.join(folder, v["id"] + ".db"))]

    def save(self):
        entries = [a.entry for a in self.all]
        for n, v in self.skipped:
            entries.insert(n, v)
        eet.write_safely(self._json, json.dumps(entries, ensure_ascii=False, indent=1).encode())

    def new(self, name, game="", source="en", target="it", personal=False):
        x = Database(dict(id=uuid.uuid4().hex[:12], name=name, game=game, source=source, target=target, enabled=True, personal=personal),
                     self.folder)
        self.all.insert(0, x) if personal else self.all.append(x)
        self.save()
        return x

    def import_file(self, path, source="en", target="it", progress=None):
        """Creates a database from a file, taking the languages from names such as BDD_Fallout4_EN-IT."""
        pairs, game = read_pairs(path)
        if not pairs:
            raise ValueError(T("e_nodb"))
        base = os.path.splitext(os.path.basename(path))[0]
        m = re.search(_LANGUAGE_PAIR, base)  # BDD_Fallout4_EN-IT from EET4, seventysix_en_it from xTranslator
        if m and m.group(1).lower() in MOD_LANGUAGES and m.group(2).lower() in MOD_LANGUAGES:
            source, target = m.group(1).lower(), m.group(2).lower()
        name = re.sub(r"^BDD_|" + _LANGUAGE_PAIR, "", base)
        game = game or next((g for n, g in _GAME_BY_NAME if n in name.lower().replace(" ", "")), "")
        x = self.new(name, game, source, target)
        try:
            x.fill_new(pairs, progress or (lambda x: None))
        except Exception:
            self.remove(x)
            raise
        x.close()
        return x

    def remove(self, x):
        x.close()
        self.all.remove(x)
        self.save()
        try:
            os.remove(x.file)
        except OSError:
            pass

    def move(self, x, step):
        i = self.all.index(x)
        j = max(0, min(len(self.all) - 1, i + step))
        self.all.insert(j, self.all.pop(i))
        self.save()

    def personal(self, game, languages, name):
        """The personal database of that game and languages, created when first needed."""
        for x in self.all:
            v = x.entry
            if v.get("personal") and v["game"] == game and (v["source"], v["target"]) == tuple(languages):
                return x
        return self.new(name, game, *languages, personal=True)

    def active(self, game, languages):
        """The enabled ones for these languages: personal first, then those of the game, then the others, each in list order."""
        v = [x for x in self.all if x.entry["enabled"] and (x.entry["source"], x.entry["target"]) == tuple(languages)]
        return sorted(v, key=lambda x: (x.entry["game"] not in ("", game), not x.entry.get("personal")))


def best_match(text, databases, numbers=True, punctuation=True):
    """(translation, database) from the first database that has the text, or None."""
    for a in databases:
        for o, t, *_ in a.exact_matches(text):
            if o != text and (not numbers and NUMBER.findall(o) != NUMBER.findall(text) or
                              not punctuation and match_key(o, False) == match_key(text, False)):
                continue
            x = adapt(text, o, t)
            if x is not None:
                return x, a
    return None
