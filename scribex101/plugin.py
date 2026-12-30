"""Reads the texts of a plugin and builds it with the translations. Whatever is not text is kept byte for byte."""
import os
import re
import struct
import zlib

from .eet import CATEGORIES
from .games import SCRIPT_FIELDS, detect
from .language import MOD_LANGUAGES, T
from .row import EMPTY, SCRIPT, Row, hash_edid, hash_without_edid

COMPRESSED, LOCALIZED = 0x40000, 0x80
_MESH = {"ACTI", "TERM", "BOOK", "CONT", "DOOR", "MISC", "FURN", "CREA", "KEYM", "ALCH", "NOTE", "RACE"}
# Characters with no glyph in any New Vegas font: they vanish in game.
NO_GLYPH_FNV = set("€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ\xa0¢£¤¥¦§¨©ª«¬\xad®¯°±²³´µ¶·¸¹º»¼½ÅÐ×åð÷ýþÿ")


class BuildError(Exception):
    """The plugin cannot be written. `rows`: [(row, reason)]."""

    def __init__(self, message, rows=()):
        super().__init__(message)
        self.rows = list(rows)


def split_fields(data):
    """Record body -> [(field, bytes, needs_XXXX)]"""
    out, i, big_size = [], 0, None
    end = len(data)
    while i < end:
        if i + 6 > end:
            raise ValueError(T("e_damaged"))
        t = data[i:i + 4]
        n = struct.unpack_from("<H", data, i + 4)[0]
        i += 6
        if t == b"XXXX":
            big_size = struct.unpack_from("<I", data, i)[0]
            i += n
            continue
        x = big_size is not None
        if x:
            n, big_size = big_size, None
        if i + n > end:
            raise ValueError(T("e_damaged"))
        out.append((t.decode("latin-1"), data[i:i + n], x))
        i += n
    return out


def join_fields(subs):
    out = []
    for t, d, x in subs:
        t = t.encode("latin-1")
        if x or len(d) > 0xFFFF:
            out += [b"XXXX\4\0", struct.pack("<I", len(d)), t, b"\0\0", d]
        else:
            out += [t, struct.pack("<H", len(d)), d]
    return b"".join(out)


def record_texts(rec_type, subs, game):
    """[(position, field, .eet occurrence, .sst index)]: the only rule that matches rows and fields."""
    wanted = game.fields_of(rec_type)
    out, counts, rank, epft, since_epft, response, non_empty = [], {}, 0, None, 99, 0, 0
    if rec_type == "GMST" and not next((d for t, d, _ in subs if t == "EDID"), b"").startswith(b"s"):
        return out
    # note with DATA 3 is a recording: TNAM is a reference, not text
    is_recording = rec_type == "NOTE" and any(t == "DATA" and d == b"\3" for t, d, _ in subs)
    for k, (t, d, _) in enumerate(subs):
        since_epft += 1
        if rec_type == "FACT" and t == "RNAM" and len(d) == 4:
            rank = struct.unpack("<i", d)[0]
        if t == "EPFT" and len(d) == 1:
            epft, since_epft = d[0], 0
        if rec_type == "INFO" and (t == "TRDA" and len(d) > 4 or t == "TRDT" and len(d) > 12):
            response = d[4 if t == "TRDA" else 12]
        if rec_type == "INNR" and t == "VNAM":
            non_empty = 0
        if t not in wanted:
            continue
        i = counts[t] = counts.get(t, -1) + 1
        if rec_type == "INNR":
            non_empty += bool(d.strip(b"\0 "))
        if is_recording and t == "TNAM":
            continue
        if t == "FULL" and k and subs[k - 1][0] == "XPCI":  # Oblivion references: leftover of the editor, unused
            continue
        if rec_type == "PERK" and (t == "EPFD" and (epft != 7 or since_epft > 3) or t == "EPF2" and (epft != 4 or since_epft > 2)):
            continue
        # EET4 numbers rank titles by rank and lines by response number, not by order;
        # in naming rules (INNR) it restarts at each group and skips empty ones
        occ = rank if rec_type == "FACT" and t in ("MNAM", "FNAM") else \
            response if rec_type == "INFO" and t == "NAM1" and response else non_empty if rec_type == "INNR" else i + 1
        out.append((k, t, occ, i))
    return out


# Oblivion Remastered: the text is in a string table, under this key
STRING_KEY = re.compile(r"LOC_[A-Z]{2}_\S+")


class Plugin:
    def __init__(self, path, languages=("en", "it")):
        self.path = os.path.abspath(path)
        with open(path, "rb") as f:
            self.buf = f.read()
        b = self.buf
        if len(b) < 24:
            raise ValueError(T("e_damaged"))
        # record and group headers: 20 bytes in Oblivion, 24 in the later games
        self.header_size = 20 if detect(b[:24]).id == "oblivion" else 24
        _, _, subs = self._open(0)
        z = lambda d: d.split(b"\0")[0].decode("cp1252", "replace")
        self.masters = [z(d) for t, d, _ in subs if t == "MAST"]
        self.name = os.path.basename(path)
        self.game = detect(b[:24], self.masters, self.name).with_languages(languages)
        self.localized = bool(struct.unpack_from("<I", b, 8)[0] & LOCALIZED) and self.game.id not in ("fnv", "oblivion")
        self.crc = zlib.crc32(b) & 0xFFFFFFFF

    def _open(self, pos):
        size, flags = struct.unpack_from("<II", self.buf, pos + 4)
        start = pos + self.header_size
        if start + size > len(self.buf):
            raise ValueError(T("e_damaged"))
        data = self.buf[start:start + size]
        if flags & COMPRESSED and data:
            try:
                data = zlib.decompress(data[4:])
            except zlib.error:
                raise ValueError(T("e_damaged")) from None
        return flags, size, split_fields(data)

    def _records(self):
        """(position, type, fid, parent topic) of every record, without recursion."""
        b, pos, end, stack = self.buf, 0, len(self.buf), []
        while pos < end:
            while stack and pos >= stack[-1][0]:
                stack.pop()
            if pos + self.header_size > end:
                raise ValueError(T("e_damaged"))
            size = struct.unpack_from("<I", b, pos + 4)[0]
            if b[pos:pos + 4] == b"GRUP":
                if size < self.header_size:
                    raise ValueError(T("e_damaged"))
                label, group_type = struct.unpack_from("<Ii", b, pos + 8)
                stack.append((pos + size, label if group_type == 7 else None))
                pos += self.header_size
                continue
            topic = next((e for _, e in reversed(stack) if e is not None), None)
            yield pos, b[pos:pos + 4].decode("latin-1"), struct.unpack_from("<I", b, pos + 12)[0], topic
            pos += self.header_size + size

    def rows(self, tables=None):
        """All texts. tables: {id: text} for localized plugins (see strings.py)."""
        out, edid_topic, g = [], {}, self.game
        fo4 = g.id not in ("fnv", "oblivion")
        for pos, rec_type, fid, topic in self._records():
            if not g.fields_of(rec_type) and rec_type != "DIAL":
                continue
            flags, _, subs = self._open(pos)
            edid = next((g.decode(d.split(b"\0")[0]) for t, d, _ in subs if t == "EDID"), "")
            if rec_type == "DIAL":
                edid_topic[fid] = edid
            shown_edid = edid_topic.get(topic, "") if rec_type == "INFO" else edid
            h = hash_edid(edid) if edid else hash_without_edid(fid)
            found = record_texts(rec_type, subs, g)
            if not found:
                continue
            max_idx = {}
            for _, c, _, i in found:
                max_idx[c] = i
            info = self._context(rec_type, subs, g)
            mesh = next((d.split(b"\0")[0].decode("cp1252", "replace") for t, d, _ in subs
                         if t == "MODL" and (not fo4 or d[-5:-1].lower() == b".nif")), "")
            is_first = True
            for k, field, occ, i in found:
                d, sid, table = subs[k][1], 0, 0
                script = field in SCRIPT_FIELDS or rec_type == "TES4"
                if self.localized and rec_type != "TES4":
                    if len(d) != 4:
                        continue
                    sid = struct.unpack("<I", d)[0]
                    if not sid:
                        continue
                    table, text = (tables or {}).get(sid, (0, ""))
                else:
                    text = g.decode(d.rstrip(b"\0") if field in SCRIPT_FIELDS else d.split(b"\0")[0])
                if not text.strip() and not sid:
                    continue
                note = info.get(k, info.get("", ""))
                if fo4:
                    if is_first and mesh and rec_type not in ("TES4", "NPC_", "INFO"):
                        note = "Meshes : " + mesh
                    is_first = False
                elif not note and field == "FULL" and rec_type in _MESH and mesh:
                    note = "Meshes : " + mesh
                cat = 11 if field in SCRIPT_FIELDS else CATEGORIES.get(rec_type, 0xFFFFFFFF)
                if fo4:
                    cat = {"LIGH": 23, "FLOR": 13, "WATR": 39}.get(rec_type, cat)
                if rec_type == "NPC_":
                    acbs = next((x for t, x, _ in subs if t == "ACBS"), b"\0" * 4)
                    cat = 2 if acbs[0] & 1 else 1
                out.append(Row(rec_type, fid, shown_edid, field, occ, text, "", SCRIPT if script or g.id == "oblivion" and STRING_KEY.fullmatch(text) else EMPTY, i,
                               max_idx[field], table, sid, h, note, cat))
        return out

    def _context(self, rec_type, subs, g):
        if rec_type == "TES4":
            return {"": "Master Files :\r\n" + "".join("%02d - %s\r\n" % x for x in enumerate(self.masters))}
        if rec_type != "QUST" or g.id not in ("fnv", "oblivion"):
            return {}
        out, stage, n = {}, None, -1
        for k, (t, d, _) in enumerate(subs):
            if t == "INDX" and len(d) > 1:
                stage, n = struct.unpack_from("<h", d)[0], -1
            elif t == "QSDT":
                n += 1
            elif t == "CNAM" and stage is not None:
                out[k] = "Quest Stage : %d\r\nIndex : %d" % (stage, max(n, 0))
        return out

    def build(self, rows, progress=None):
        """-> BuildResult. `rows`: the rows to apply, already filtered. Does not write to disk."""
        if self.localized:
            raise BuildError(T("e_localized", name=self.name))
        g = self.game
        by_record, scripts = {}, {}
        for r in rows:
            if r.rec_type == "TES4" or r.field in SCRIPT_FIELDS:
                continue
            if r.field == "SCDA":
                scripts.setdefault(r.fid, []).append(r)
            else:
                by_record.setdefault(r.fid, {}).setdefault(r.field, []).append(r)
        res = BuildResult()
        errors, used, changed, b = [], set(), [], self.buf
        pieces, copied, growth = [], 0, []  # growth: (position, difference)
        for pos, rec_type, fid, _ in self._records():
            own_rows, script = by_record.get(fid), scripts.get(fid)
            if not own_rows and not script:
                continue
            flags, size, subs = self._open(pos)
            was_changed = False
            for k, field, occ, _ in record_texts(rec_type, subs, g):
                candidates = [r for r in (own_rows or {}).get(field, ()) if r.rec_type == rec_type]
                if not candidates:
                    continue
                old = subs[k][1]
                text = g.decode(old.split(b"\0")[0])
                # same record, field and original; among twins the one with the right number wins
                identical = [r for r in candidates if r.original == text]
                r = next((r for r in identical if r.occ == occ and id(r) not in used),
                         next((r for r in identical if r.occ == occ), identical[0] if identical else None))
                if r is None:
                    if any(x.occ == occ for x in candidates):
                        changed.append((fid, field, occ))  # the mod has changed since it was translated
                    continue
                used.add(id(r))
                try:
                    new = g.encode_text(r.translation) + b"\0"
                except UnicodeEncodeError as e:
                    errors.append((r, T("e_char", c=e.object[e.start:e.end])))
                    continue
                if g.id == "fnv":
                    lost = set(r.translation) & NO_GLYPH_FNV - set(r.original)
                    if lost:
                        res.warnings.append((r, " ".join(sorted(lost))))
                res.applied += 1
                if new[:-1] != old.split(b"\0")[0]:  # the same bytes: not even a missing terminator is added
                    subs[k] = (field, new, subs[k][2])
                    was_changed = True
            if script and rec_type == "SCPT":
                script.sort(key=lambda r: r.occ)
                used.update(map(id, script))
                try:
                    c = next(k for k, s in enumerate(subs) if s[0] == "SCDA")
                    h = next(k for k, s in enumerate(subs) if s[0] == "SCHR")
                    code = replace_script_strings(subs[c][1], [(r.original, r.translation) for r in script],
                                                  MOD_LANGUAGES[g.languages[0]][1], MOD_LANGUAGES[g.languages[1]][1])
                    header = bytearray(subs[h][1])
                    struct.pack_into("<I", header, 8, len(code))
                    subs[c], subs[h] = ("SCDA", code, subs[c][2]), ("SCHR", bytes(header), subs[h][2])
                    was_changed = True
                    res.applied += len(script)
                except (ValueError, StopIteration, UnicodeEncodeError, struct.error) as e:
                    errors.append((script[0], T("e_script")))
            if not was_changed:
                continue
            body = join_fields(subs)
            if flags & COMPRESSED:
                body = struct.pack("<I", len(body)) + zlib.compress(body)
            pieces += [b[copied:pos + 4], struct.pack("<I", len(body)), b[pos + 8:pos + self.header_size], body]
            copied = pos + self.header_size + size
            growth.append((pos, len(body) - size))
            if progress:
                progress(pos / len(b))
        if errors:
            raise BuildError(T("e_rows", n=len(errors)), errors)
        pieces.append(b[copied:])
        out = bytearray(b"".join(pieces))
        self._fix_groups(out, growth)
        changed = set(changed)
        for r in rows:
            if id(r) not in used and r.rec_type != "TES4" and r.field not in SCRIPT_FIELDS:
                (res.mismatched if r.key in changed else res.not_found).append(r)
        res.data = bytes(out)
        return res

    def _fix_groups(self, out, growth):
        from bisect import bisect_left
        from itertools import accumulate
        if not growth:
            return
        positions = [p for p, _ in growth]
        totals = [0, *accumulate(d for _, d in growth)]
        b, pos, end, stack = self.buf, 0, len(self.buf), []
        while pos < end:
            size = struct.unpack_from("<I", b, pos + 4)[0]
            if b[pos:pos + 4] != b"GRUP":
                pos += self.header_size + size
                continue
            i, j = bisect_left(positions, pos), bisect_left(positions, pos + size)
            new_size = size + totals[j] - totals[i]
            if new_size < 0:  # a group shorter than its contents
                raise BuildError(T("e_damaged"))
            if new_size > 0xFFFFFFFF:
                raise BuildError(T("e_too_big"))
            struct.pack_into("<I", out, pos + totals[i] + 4, new_size)
            pos += self.header_size


class BuildResult:
    def __init__(self):
        self.data, self.applied = b"", 0
        self.warnings, self.mismatched, self.not_found = [], [], []
        self.too_long, self.lost_links = [], []  # Morrowind only


def replace_script_strings(code, pairs, source_encoding="cp1252", target_encoding="cp1252"):
    """Replaces the strings inside a compiled New Vegas script: [(original, translation)] in order.

    A string is u16 length + text inside a command (u16 opcode, u16 length); the length of the Begin block must be
    updated too. If jumps count instructions, not bytes, so they stay valid."""
    out, i, k, block_start, block_body = bytearray(), 0, 0, None, 0
    while i < len(code):
        pre = b""
        if code[i:i + 2] == b"\x1c\0":
            pre = code[i:i + 4]
            i += 4
        op, n = struct.unpack_from("<HH", code, i)
        arg = code[i + 4:i + 4 + n]
        i += 4 + n
        if len(arg) != n:
            raise ValueError("instruction %04X runs past the end" % op)
        p = 0
        while k < len(pairs):
            o = pairs[k][0].encode(source_encoding)
            q = arg.find(struct.pack("<H", len(o)) + o, p)
            if q < 0:
                break
            if op < 0x100:
                raise ValueError("string inside an expression: %s" % pairs[k][0])
            t = pairs[k][1].encode(target_encoding)
            arg = arg[:q] + struct.pack("<H", len(t)) + t + arg[q + 2 + len(o):]
            p = q + 2 + len(t)
            k += 1
        if op == 0x10:
            block_start = len(out) + len(pre) + 6
        out += pre + struct.pack("<HH", op, len(arg)) + arg
        if op == 0x10:
            block_body = len(out)
        if op == 0x11 and block_start is not None:
            struct.pack_into("<I", out, block_start, len(out) - block_body)
            block_start = None
    if k != len(pairs):
        raise ValueError("string not found: %s" % pairs[k][0])
    return bytes(out)
