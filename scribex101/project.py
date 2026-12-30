"""An open translation: rows, source file, plugin. Everything the interface uses."""
import csv
import os
import zlib

from . import eet, exchange, sst, strings
from .games import GAMES
from .helpers import Glossary
from .language import MOD_LANGUAGES, T
from .plugin import BuildError, Plugin
from .row import EMPTY, TRANSLATED, VALIDATED, hash_edid, hash_without_edid
from .tes3 import OPENMW_EXTENSIONS, Tes3Plugin, is_tes3
from .tes3_ids import SST_LABEL, is_synthetic
from .text_files import TEXT_EXTENSIONS, TextFile

PLUGIN_EXTENSIONS = (".esp", ".esm", ".esl", *OPENMW_EXTENSIONS)
READY_STATES = (TRANSLATED, VALIDATED)
_ORIGINALS_FOLDERS = ("original", "originale")  # subfolders where the original plugin is also looked for


class Project:
    def __init__(self, languages=("en", "it")):
        self.languages = tuple(languages)
        self.rows, self.path, self.plugin = [], "", None
        self.eet_file = self.sst_file = None
        self.modified = False
        self.glossary = Glossary()
        self.previous = {}  # {id(row): (original, translation)} from before, where the new mod version changed the text
        self.orphans = 0  # .sst rows that the plugin does not have

    @classmethod
    def open(cls, path, languages=("en", "it"), mod=None):
        """mod: the plugin of this translation, if already known and not found next to the file."""
        p, ext = cls(languages), os.path.splitext(path)[1].lower()
        if ext == ".xml" and exchange.xml_kind(path):
            raise ValueError(T("e_xml"))
        if ext in PLUGIN_EXTENSIONS + TEXT_EXTENSIONS:
            p.plugin = p._read(path)
            p.rows = p._plugin_rows()
        elif ext == ".eet":
            p.eet_file, p.rows = eet.read(path)
            p.path = path
            max_idx = {}
            for r in p.rows:
                max_idx[r.fid, r.field] = max(r.idx, max_idx.get((r.fid, r.field), 0))
            for r in p.rows:
                r.idx_max = max_idx[r.fid, r.field]
                r.hash = hash_edid(r.ext_id or r.edid) if r.ext_id is not None else \
                    hash_edid(r.edid) if r.edid and r.rec_type != "INFO" else hash_without_edid(r.fid)
        elif ext == ".sst":
            p.sst_file, p.rows = sst.read(path)
            p.path = path
        else:
            raise ValueError(T("e_format", x=ext or os.path.basename(path)))
        if ext not in PLUGIN_EXTENSIONS + TEXT_EXTENSIONS:
            found = p.find_plugin()
            if found:
                p.link(found)
            elif mod:
                try:
                    p.link(mod)
                except (OSError, ValueError):
                    p.plugin = None  # the translation opens anyway; the user can link the mod
        return p

    def _read(self, path, languages=None):
        if path.lower().endswith(TEXT_EXTENSIONS):
            return TextFile(path, languages or self.languages)
        if is_tes3(path):
            return Tes3Plugin(path, languages or self.languages, self.languages[0])
        return Plugin(path, languages or self.languages)

    def _plugin_rows(self):
        tables = {}
        if self.plugin.localized:
            tables = strings.by_id(strings.load(self.plugin, self.plugin.game.suffixes[0]), self.plugin.game)
            if not tables:
                raise ValueError(T("e_localized", name=self.plugin.name))
        return self.plugin.rows(tables)

    @staticmethod
    def translations_beside(path):
        """Translations next to a mod that carry its name, most recent first."""
        folder, name = os.path.split(os.path.abspath(path))
        base = os.path.splitext(name)[0].casefold()
        out = []
        for f in os.listdir(folder):
            b, e = os.path.splitext(f.casefold())
            if e == ".eet" and (b == base or b[:-9] == base and b[-9] == "_") or \
                    e == ".sst" and (b == base or b.rsplit("_", 2)[0] == base):
                out.append(os.path.join(folder, f))
        return sorted(out, key=os.path.getmtime, reverse=True)

    def find_plugin(self):
        """The plugin next to the file: for an .eet it must match the CRC in the name."""
        folder, base = os.path.split(os.path.abspath(self.path))
        base = os.path.splitext(base)[0]
        name, _, crc = base.rpartition("_")
        is_eet = self.eet_file is not None
        names = [name, base] if is_eet and len(crc) == 8 else [base]
        if self.sst_file:
            names = [base, base.rsplit("_", 2)[0]]
        for d in (folder, *(os.path.join(folder, x) for x in _ORIGINALS_FOLDERS)):
            for n in names:
                for e in PLUGIN_EXTENSIONS + (TEXT_EXTENSIONS if is_eet else ()):
                    f = os.path.join(d, n + e)
                    # an .xml with the same name may be the exported translation, not the mod
                    if n and os.path.isfile(f) and not (e == ".xml" and exchange.xml_kind(f)):
                        if is_eet and n == name and len(crc) == 8 and "%08X" % _crc(f) != crc.upper():
                            continue
                        return f
        return None

    def link(self, path):
        """Attaches the original plugin. An .sst takes its untranslated rows and record names from it."""
        self.plugin = self._read(path)
        if self.sst_file is None:
            return
        try:
            new_rows = self._plugin_rows()
        except ValueError:
            self.plugin = None
            raise
        by_index, by_text = {}, {}
        for r in self.rows:
            by_index.setdefault((_normalize_fid(r.fid), r.field, r.idx), []).append(r)
            by_text.setdefault((_normalize_fid(r.fid), r.field, r.original), []).append(r)
        used = set()
        for n in new_rows:
            v = next((r for r in by_index.get((_normalize_fid(n.fid), n.field, n.idx), ()) if r.original == n.original),
                     next(iter(by_text.get((_normalize_fid(n.fid), n.field, n.original), ())), None))
            if v:
                n.translation, n.state, n.collab, n.bits, n.origin = v.translation, v.state, v.collab, v.bits, v.origin
                used.add(id(v))
        rest = [r for r in self.rows if id(r) not in used]
        self.orphans = len(rest)
        self.rows = new_rows + rest

    def set_target_language(self, language):
        """Changes the target language: it decides encoding and names of the files written."""
        self.languages = self.languages[0], language
        if self.plugin:
            self.plugin.game = self.plugin.game.with_languages(self.languages)

    @property
    def name(self):
        return os.path.basename(self.path or (self.plugin.path if self.plugin else ""))

    @property
    def game(self):
        if self.plugin:
            return self.plugin.game
        if self.eet_file:
            return next((g for g in GAMES.values() if g.eet_name == self.eet_file.game), None)
        if self.sst_file and SST_LABEL in self.sst_file.labels:
            return GAMES["morrowind"]

    def change(self, r, translation=None, state=None):
        """True if the row really changed. A new translation becomes "translated", a cleared one "empty"."""
        if r.script:
            return False
        before = r.translation, r.state
        if translation is not None and translation != r.translation:
            r.translation, r.state = translation, TRANSLATED if translation else EMPTY
        if state is not None and (r.translation or state == EMPTY):
            r.state = state
        was_changed = before != (r.translation, r.state)
        self.modified |= was_changed
        return was_changed

    def save(self, path):
        """The extension decides the format. Returns how many rows were written.

        From an .eet, an .sst is only a lossy copy: the working file stays the .eet."""
        if os.path.splitext(path)[1].lower() == ".sst" and not isinstance(self.plugin, TextFile):
            f = self.sst_file or sst.SstFile(masters=[m.lower() for m in self.plugin.masters] if self.plugin else [])
            n = sst.write(path, self.rows, f)
            if self.path.lower().endswith(".eet"):
                return n
        elif path.lower().endswith(".eet"):
            f = self.eet_file or eet.EetFile(self.game.eet_name if self.game else "")
            eet.write(path, self.rows, f)
            n = len(self.rows)
        else:
            raise ValueError(T("e_save_ext"))
        self.path, self.modified = path, False
        return n

    def suggested_name(self, ext):
        """For .eet, the EET4 name: plugin plus CRC."""
        if ext == ".eet" and self.plugin:
            return "%s_%08X.eet" % (getattr(self.plugin, "base_name", None) or os.path.splitext(self.plugin.name)[0], self.plugin.crc)
        base = os.path.splitext(self.plugin.name if self.plugin else self.name)[0]
        known = set(MOD_LANGUAGES) | {v[2] for v in MOD_LANGUAGES.values()} | {"cn"}
        if ext == ".sst" and not (base.count("_") > 1 and set(base.lower().rsplit("_", 2)[1:]) <= known):
            base += "_%s_%s" % (self.plugin.game.suffixes if self.plugin else self.languages)
        return base + ext

    def build(self, destination, states=READY_STATES, progress=None):
        """Writes the translated plugin (or the three text files, if localized) and rereads it. -> BuildResult"""
        if not self.plugin:
            raise BuildError(T("e_need_plugin"))
        ready = [r for r in self.rows if r.translation and r.state in states and not r.script]
        texts = isinstance(self.plugin, TextFile)
        selected = [r for r in ready if texts or not r.menu]
        if not selected:
            raise BuildError(T("e_nothing"))
        if self.plugin.localized:
            res = self._build_strings(destination, selected)
            res.menu = len(ready) - len(selected)
            return res
        if os.path.exists(destination) and os.path.samefile(destination, self.plugin.path):
            raise BuildError(T("e_overwrite"))
        res = self.plugin.build(selected, progress)
        eet.write_safely(destination, res.data)
        res.written, res.menu = [destination], len(ready) - len(selected)
        res.misplaced = self._verify(destination, selected, res)
        return res

    def _verify(self, path, selected, res):
        """Rereads the written plugin and checks that every text is in place."""
        excluded = {id(r) for r in res.mismatched + res.not_found}
        texts = {}
        for r in self._read(path, self.languages[1:] * 2).rows():
            texts.setdefault((r.fid, r.field), []).append(r.original)
        return [r for r in selected if id(r) not in excluded and r.field != "SCDA" and r.rec_type != "TES4" and r.translation.strip()
                and r.translation not in texts.get((r.fid, r.field), ())]

    def _build_strings(self, folder, selected):
        from .plugin import BuildResult
        p, res = self.plugin, BuildResult()
        orig, dest = (strings.load(p, l) for l in p.game.suffixes)
        by_sid = {r.sid: r for r in selected if r.sid}
        without_sid = [r for r in selected if not r.sid]
        errors = []
        os.makedirs(folder, exist_ok=True)
        res.written, res.misplaced = [], []
        for i, ext in enumerate(strings.EXTENSIONS):
            table = dict(orig.get(i, {}))
            table.update((k, v) for k, v in dest.get(i, {}).items() if k in table)
            for sid in table.keys() & by_sid.keys():
                r = by_sid[sid]
                try:
                    table[sid] = p.game.encode_text(r.translation)
                    res.applied += 1
                except UnicodeEncodeError as e:
                    errors.append((r, T("e_char", c=e.object[e.start:e.end])))
            res.written.append((os.path.join(folder, "%s_%s.%s" % (os.path.splitext(p.name)[0], p.game.suffixes[1],
                                                                  ext)), strings.write_table(table, i)))
        if errors:
            raise BuildError(T("e_rows", n=len(errors)), errors)
        for f, d in res.written:
            eet.write_safely(f, d)
        res.written = [f for f, _ in res.written]
        res.not_found = without_sid
        return res

    def compare(self, other):
        """-> {id(row): (reason, text of the other)} for rows that differ or are missing in the other file."""
        by_index, by_text = {}, {}
        for r in other.rows:
            by_index.setdefault((_normalize_fid(r.fid), r.field, r.idx), r)
            by_text.setdefault((_normalize_fid(r.fid), r.field, r.original), r)
        out = {}
        for r in self.rows:
            if r.script:
                continue
            a = by_text.get((_normalize_fid(r.fid), r.field, r.original))
            if a is None:
                a = by_index.get((_normalize_fid(r.fid), r.field, r.idx))
                out[id(r)] = ("cmp_original", a.original) if a else ("cmp_missing", "")
            elif a.translation != r.translation:
                out[id(r)] = ("cmp_translation", a.translation)
        return out

    def take_from(self, other):
        """[(row, translation, state)] that another file has for these rows: same record first, then same text.

        The state is kept only when the record is the same, so an old translation carries over to a new mod version.
        An already translated plugin has no originals: only the position counts, and unchanged texts are skipped."""
        out = []
        if other.plugin and not other.path:
            idx = {(_normalize_fid(r.fid), r.rec_type, r.field, r.idx): r.original for r in other.rows}
            for r in self.rows:
                t = idx.get((_normalize_fid(r.fid), r.rec_type, r.field, r.idx))
                if t and t != r.original and not r.script and r.field != "SCDA":
                    out.append((r, t, TRANSLATED))
            return out
        same_record, by_text, by_position = {}, {}, {}
        for r in other.rows:
            if r.translation and not r.script:
                by_position.setdefault((_normalize_fid(r.fid), r.field, r.idx), r)
                same_record.setdefault((_normalize_fid(r.fid), r.field, r.original), (r.translation, r.state))
                by_text.setdefault(r.original, (r.translation, TRANSLATED))
        for r in self.rows:
            t = None if r.script else same_record.get((_normalize_fid(r.fid), r.field, r.original)) or by_text.get(r.original)
            if t:
                out.append((r, *t))
            elif not r.script and not r.translation:
                v = by_position.get((_normalize_fid(r.fid), r.field, r.idx))
                if v and v.original != r.original:
                    self.previous[id(r)] = v.original, v.translation
        return out

    def export_csv(self, path, rows):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(("Key", "Type", "EditorID", "Original", "Translation"))
            for r in rows:
                w.writerow(("%08X:%s:%d" % (r.fid, r.field, r.idx), r.rec_type, r.edid, r.original, r.translation))
        return len(rows)

    def export_xml(self, path, rows, kind):
        """xTranslator (exchange.XT) or EET4 (exchange.EET) XML, with the translated rows among those given."""
        name = self.plugin.name if self.plugin else os.path.splitext(self.name)[0]
        suffixes = self.game.suffixes if self.game else [MOD_LANGUAGES[l][2] for l in self.languages]
        return exchange.write(path, rows, kind, name, suffixes)

    def from_xml(self, path):
        """[(row, translation, state)] from an XML exported by xTranslator, EET4 or this program."""
        return exchange.read_for(path, self.rows, exchange.xml_kind(path), _normalize_fid)

    def from_csv(self, path):
        """[(row, translation, state)] from a CSV: the exact row if there is a Key column, else by original text."""
        from .database import read_pairs
        with open(path, encoding="utf-8-sig", newline="") as f:
            text = f.read()
        first_line = text.split("\n", 1)[0]
        entries = list(csv.DictReader(text.splitlines(True), delimiter=max(",;\t", key=first_line.count)))
        if entries and {"Key", "Original", "Translation"} <= set(entries[0]):
            translations = {(v["Key"], v["Original"].replace("\r\n", "\n")): v["Translation"] for v in entries}
            f = lambda r: translations.get(("%08X:%s:%d" % (r.fid, r.field, r.idx), r.original.replace("\r\n", "\n")))
        else:
            translations = {o.replace("\r\n", "\n"): t for o, t, *_ in read_pairs(path)[0]}
            f = lambda r: translations.get(r.original.replace("\r\n", "\n"))
        out = []
        for r in self.rows:
            t = None if r.script else f(r)
            if t:
                if "\r\n" in r.original:
                    t = t.replace("\r\n", "\n").replace("\n", "\r\n")
                out.append((r, t, TRANSLATED))
        return out


def _crc(f):
    with open(f, "rb") as h:
        return zlib.crc32(h.read()) & 0xFFFFFFFF


def _normalize_fid(f):
    """The first byte depends on the master order: only "own record or master record" matters here."""
    return f if is_synthetic(f) else f & 0xFFFFFF | (0x01000000 if f >> 24 else 0)
