"""Morrowind plugins (TES3): lists the texts and rebuilds the file. Same interface as plugin.Plugin.

File: a flat list of records, no groups, no compression. Record header, 16 bytes: type, size, unused, flags. Subrecord
header, 8 bytes: type, size (u32, so there is no XXXX).

Never offered, because the game looks these up by text and a translated copy would no longer match:
- cell names (CELL NAME), also used by door destinations (CELL/NPC_/CREA DNAM), AI packages (CNDT), INFO ANAM, PGRD NAME
  and script commands such as PositionCell;
- topic names (DIAL NAME): they are ids, used by AddTopic and by the links the game makes out of the dialogue text;
- script source and compiled scripts (SCPT), shown read-only.
The one exception is INFO BNAM, the result script: the file has only its source, which the game compiles when it runs, so
the texts it shows to the player can change without touching anything else.
"""
import os
import re
import struct
import zlib

from .eet import CATEGORIES
from .games import GAMES, SCRIPT_FIELDS
from .language import T
from .plugin import BuildError, BuildResult
from .row import EMPTY, SCRIPT, Row, hash_edid
from .tes3_ids import Assigner

HEADER, SUBHEADER = 16, 8
RANK_SIZE = 32  # FACT RNAM is a char[32], padded with zeros
# Bytes the original engine has room for. Longer texts are written and reported; OpenMW has no such limits.
LIMITS = {"FNAM": 31, ("INFO", "NAME"): 512}
OPENMW_EXTENSIONS = (".omwaddon", ".omwgame")  # same format, but only OpenMW reads them
SPOKEN = (0, 2, 3)  # DIAL types whose responses get topic links: topic, greeting, persuasion

_COMMAND = re.compile(rb'[ \t]*(?:(?:"[^"\r\n]*"|[^\s",;]+)[ \t]*->[ \t]*)?(choice|messagebox|say)\b', re.I)
_LITERAL = re.compile(rb'"([^"\r\n]*)"|;')
_WORD = re.compile(r"\w+")


def is_tes3(path):
    with open(path, "rb") as f:
        return f.read(4) == b"TES3"


def _cut(data):
    return data.split(b"\0", 1)[0]


def script_literals(source):
    """[(start, end)] of the texts a result script shows: Choice and MessageBox take only texts, Say a file and then a text."""
    out, pos = [], 0
    for line in source.splitlines(True):
        m = _COMMAND.match(line)
        if m:
            found = []
            for q in _LITERAL.finditer(line, m.end()):
                if q[1] is None:  # a comment
                    break
                found.append((pos + q.start(1), pos + q.end(1)))
            out += found[1:] if m[1].lower() == b"say" else found
        pos += len(line)
    return out


class Slot:
    """One text of a record: bytes start..end of subrecord `sub`."""
    __slots__ = ("sub", "field", "index", "start", "end")

    def __init__(self, sub, field, index, start, end):
        self.sub, self.field, self.index, self.start, self.end = sub, field, index, start, end


def slots_of(rec_type, subs, game):
    """The only rule that pairs rows and fields: reading and building both use it."""
    wanted, out, count = game.fields_of(rec_type), [], {}
    for k, (field, data) in enumerate(subs):
        if field not in wanted:
            continue
        if (rec_type, field) == ("INFO", "BNAM"):
            spans = script_literals(_cut(data))
        elif field == "HEDR":  # f32 version, u32 flags, char author[32], char description[256], u32 records
            spans = [(a, a + len(_cut(data[a:b]))) for a, b in ((8, 40), (40, 296))] if len(data) >= 296 else []
        elif field in SCRIPT_FIELDS:
            spans = [(0, len(data.rstrip(b"\0")))]
        else:
            spans = [(0, len(_cut(data)))]
        for a, b in spans:
            i = count[field] = count.get(field, -1) + 1
            out.append(Slot(k, field, i, a, b))
    return out


class Tes3Plugin:
    localized = False

    def __init__(self, path, languages=("en", "it"), id_language=None):
        """id_language: the language whose code page reads the record ids, by default the source language. Reading a built
        plugin back needs the original one, or ids with accented or Cyrillic letters would not match."""
        self.path = os.path.abspath(path)
        with open(path, "rb") as f:
            self.buf = f.read()
        if self.buf[:4] != b"TES3":
            raise ValueError(T("e_not_plugin"))
        self.name = os.path.basename(path)
        self.game = GAMES["morrowind"].with_languages(languages)
        self._ids = self.game.with_languages((id_language or languages[0],) * 2)
        self.masters = [_cut(d).decode("cp1252", "replace") for t, d in self._subrecords(0) if t == "MAST"]
        self.crc = zlib.crc32(self.buf) & 0xFFFFFFFF

    def _subrecords(self, pos):
        b = self.buf
        if pos + HEADER > len(b):
            raise ValueError(T("e_damaged"))
        end = pos + HEADER + struct.unpack_from("<I", b, pos + 4)[0]
        if end > len(b):
            raise ValueError(T("e_damaged"))
        out, pos = [], pos + HEADER
        while pos < end:
            if pos + SUBHEADER > end:
                raise ValueError(T("e_damaged"))
            size = struct.unpack_from("<I", b, pos + 4)[0]
            if pos + SUBHEADER + size > end:
                raise ValueError(T("e_damaged"))
            out.append((b[pos:pos + 4].decode("latin-1"), b[pos + SUBHEADER:pos + SUBHEADER + size]))
            pos += SUBHEADER + size
        return out

    def _records(self):
        """(position, size, type, subrecords, name, id, ext_id, dialogue type) of the records that can hold texts."""
        b, pos, ids = self.buf, 0, Assigner()
        topic, kind = "", None
        while pos < len(b):
            if pos + HEADER > len(b):
                raise ValueError(T("e_damaged"))
            size = struct.unpack_from("<I", b, pos + 4)[0]
            rec_type = b[pos:pos + 4].decode("latin-1")
            if rec_type == "DIAL" or self.game.fields_of(rec_type):
                subs = self._subrecords(pos)
                first = {}
                for t, d in subs:
                    first.setdefault(t, d)
                name, ext = self._name(rec_type, first), ""
                if rec_type == "DIAL":
                    topic, kind = name, first.get("DATA", b"")[:1]
                    kind = kind[0] if kind else None
                else:
                    if rec_type == "INFO":
                        name, ext = topic, self._id_text(first.get("INAM", b""))
                    fid, ext = ids.take(rec_type, name, ext)
                    yield pos, size, rec_type, subs, name, fid, ext, kind if rec_type == "INFO" else None
            elif pos + HEADER + size > len(b):
                raise ValueError(T("e_damaged"))
            pos += HEADER + size

    def _id_text(self, data):
        return self._ids.decode(_cut(data))

    def _name(self, rec_type, first):
        if rec_type in ("MGEF", "SKIL"):
            d = first.get("INDX", b"")
            return str(struct.unpack("<i", d)[0]) if len(d) == 4 else ""
        if rec_type == "SCPT":
            return self._id_text(first.get("SCHD", b"")[:32])
        return self._id_text(first.get("NAME", b""))

    def rows(self, tables=None):
        out = []
        for _, _, rec_type, subs, name, fid, ext, _ in self._records():
            found = slots_of(rec_type, subs, self.game)
            if not found:
                continue
            last = {s.field: s.index for s in found}
            info = self._context(rec_type, subs)
            for s in found:
                text = self.game.decode(subs[s.sub][1][s.start:s.end])
                if not text.strip():
                    continue
                locked = s.field in SCRIPT_FIELDS or rec_type == "TES3"
                # the hash is that of the name in the exchange XML: a response is known by its INAM there
                out.append(Row(rec_type, fid, name, s.field, s.index + 1, text, "", SCRIPT if locked else EMPTY, s.index,
                               last[s.field], hash=hash_edid(ext or name), info=info,
                               category=CATEGORIES.get(rec_type, 0xFFFFFFFF), ext_id=ext))
        return out

    def _context(self, rec_type, subs):
        if rec_type == "TES3":
            return "Master Files :\r\n" + "".join("%02d - %s\r\n" % x for x in enumerate(self.masters))
        first = {}
        for t, d in subs:
            first.setdefault(t, d)
        if rec_type == "INFO":
            who = next((self._id_text(first[t]) for t in ("ONAM", "RNAM", "CNAM", "FNAM") if _cut(first.get(t, b""))), "")
            data = first.get("DATA", b"")
            sex = {0: "Male", 1: "Female"}.get(data[9]) if len(data) > 9 else None
            return "\r\n".join(x for x in (who and "Speaker : " + who, sex and "Sex : " + sex) if x)
        mesh = _cut(first.get("MODL", b"")).decode("cp1252", "replace")
        return "Meshes : " + mesh if mesh else ""

    def _topics(self):
        """Names of the topics of this file, casefolded."""
        names, pos, b = set(), 0, self.buf
        while pos + HEADER <= len(b):
            if b[pos:pos + 4] == b"DIAL":
                first = dict(reversed(self._subrecords(pos)))
                if first.get("DATA", b"")[:1] == b"\0":
                    names.add(self._id_text(first.get("NAME", b"")).casefold())
            pos += HEADER + struct.unpack_from("<I", b, pos + 4)[0]
        names.discard("")
        return names

    def _linked_topics(self):
        """Topics of this file and of the masters found next to it, and the length in words of the longest."""
        names = self._topics()
        for m in self.masters:
            try:
                names |= Tes3Plugin(os.path.join(os.path.dirname(self.path), os.path.basename(m)), self._ids.languages)._topics()
            except (OSError, ValueError, struct.error):
                pass  # missing or damaged: its links are not checked
        return names, max((len(_WORD.findall(n)) for n in names), default=0)

    def build(self, rows, progress=None):
        game, res = self.game, BuildResult()
        only_openmw = self.name.lower().endswith(OPENMW_EXTENSIONS)
        by_record = {}
        for r in rows:
            if not r.script:
                by_record.setdefault(r.fid, {}).setdefault((r.rec_type, r.field), []).append(r)
        topics, longest = self._linked_topics() if any(r.rec_type == "INFO" and r.field == "NAME" for r in rows) else (set(), 0)
        errors, used, changed, b = [], set(), set(), self.buf
        out, copied = [], 0
        for pos, size, rec_type, subs, name, fid, _, kind in self._records():
            mine = by_record.get(fid)
            if not mine:
                continue
            edits = {}  # subrecord -> [(start, end, new bytes)]
            for s in slots_of(rec_type, subs, game):
                candidates = mine.get((rec_type, s.field))
                if not candidates:
                    continue
                old = subs[s.sub][1][s.start:s.end]
                text = game.decode(old)
                same = [r for r in candidates if r.original == text]
                # same record, field and original text; among twins the one with the right number wins
                r = next((r for r in same if r.idx == s.index and id(r) not in used),
                         next((r for r in same if r.idx == s.index), same[0] if same else None))
                if r is None:
                    if any(x.idx == s.index for x in candidates):
                        changed.add((fid, s.field, s.index))
                    continue
                used.add(id(r))
                try:
                    new = game.encode_text(r.translation)
                except UnicodeEncodeError as e:
                    errors.append((r, T("e_char", c=e.object[e.start:e.end])))
                    continue
                if s.field == "BNAM":
                    bad = next((c for c in '"\r\n' if c in r.translation), None)
                    if bad:  # it would end the literal, and the rest would be run as script
                        errors.append((r, T("e_char", c=bad if bad == '"' else "\u21b5")))
                        continue
                if s.field == "RNAM" and len(new) >= RANK_SIZE and new != old:
                    errors.append((r, T("e_long", n=RANK_SIZE - 1)))
                    continue
                limit = None if only_openmw else LIMITS.get(s.field) or LIMITS.get((rec_type, s.field))
                if limit and len(new) > limit:
                    res.too_long.append(r)
                if s.field == "NAME" and kind in SPOKEN and self._loses_topic(r, topics, longest, name):
                    res.lost_links.append(r)
                res.applied += 1
                if new != old:
                    edits.setdefault(s.sub, []).append((s.start, s.end, new))
            if not edits:
                continue
            body = []
            for k, (field, data) in enumerate(subs):
                if k in edits:
                    data = _replace(field, data, edits[k])
                body += [field.encode("latin-1"), struct.pack("<I", len(data)), data]
            body = b"".join(body)
            out += [b[copied:pos + 4], struct.pack("<I", len(body)), b[pos + 8:pos + HEADER], body]
            copied = pos + HEADER + size
            if progress:
                progress(pos / len(b))
        if errors:
            raise BuildError(T("e_rows", n=len(errors)), errors)
        out.append(b[copied:])
        for r in rows:
            if id(r) not in used and not r.script:
                (res.mismatched if (r.fid, r.field, r.idx) in changed else res.not_found).append(r)
        res.data = b"".join(out)
        return res

    @staticmethod
    def _loses_topic(row, topics, longest, own):
        """True if the original names a topic, which the game turns into a link, and the translation no longer does."""
        if not topics:
            return False

        def named(text):
            w, found = list(_WORD.finditer(text)), set()
            for i in range(len(w)):
                for j in range(i, min(i + longest, len(w))):
                    s = text[w[i].start():w[j].end()].casefold()
                    if s in topics:
                        found.add(s)
            return found
        return bool(named(row.original) - named(row.translation) - {own.casefold()})


def _replace(field, data, edits):
    if field == "RNAM":
        return edits[0][2].ljust(RANK_SIZE, b"\0")
    # what follows the text stays: names end with a zero byte, book texts, responses and descriptions often do not
    for start, end, new in sorted(edits, reverse=True):
        data = data[:start] + new + data[end:]
    return data
