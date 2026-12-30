"""The .eet format of ESP-ESM Translator. Rewriting changes only translation and state; every other byte is kept."""
import os
import re
import struct
import zlib

from .language import T
from .row import Row
from .tes3_ids import EET_GAME, from_stored

M = 0xFFFFFFFF
_STRIP = str.maketrans("", "", " .,'\r\n?-:\t;>!)([]<%+\"*/~{}")
_ROMAN = re.compile(r"^M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")
_VAR = re.compile(r"[-+]?\d+(?:\.\d+)?|[IVXLCDM]+")
CATEGORIES = {"SCPT": 11, "TERM": 19, "BOOK": 16, "CONT": 24, "DOOR": 22, "KEYM": 12, "ALCH": 14, "NOTE": 18,
              "DIAL": 10, "INFO": 10, "REFR": 20}


def _s32(x):
    x &= M
    return x - (1 << 32) if x >> 31 else x


def _hash(s):
    """32-bit .NET Framework String.GetHashCode of the trimmed, lowercase text."""
    s = s.strip().lower()
    b = (s + "\0").encode("utf-16-le", "surrogatepass")
    n = len(b) // 2 - 1
    b += b"\0" * (-len(b) % 8)
    v = struct.unpack("<%dI" % (len(b) // 4), b)
    a = c = 352654597
    p = 0
    while n > 2:
        a = ((a << 5 & M) + a + (_s32(a) >> 27) & M) ^ v[p]
        c = ((c << 5 & M) + c + (_s32(c) >> 27) & M) ^ v[p + 1]
        p += 2
        n -= 4
    if n > 0:
        a = ((a << 5 & M) + a + (_s32(a) >> 27) & M) ^ v[p]
    return a + c * 1566083941 & M


def _p(b):
    return struct.pack("<I", len(b)) + b


def _template(s):
    """The text with numbers and Roman numerals replaced by placeholders: EET4 uses it to find similar texts."""
    if len(s) > 200:
        return b""
    out, vals, i = [], [], 0
    for m in _VAR.finditer(s):
        v, a, b = m.group(), m.start(), m.end()
        if v[0] in "IVXLCDM":
            before, after = s[a - 1] if a else " ", s[b] if b < len(s) else " "
            if before.isalnum() or after.isalnum() or "'" in (before, after) or not _ROMAN.match(v):
                continue
            if v == "I" and (after in " \r\n\t,." or b == len(s)):
                continue
        elif v[0] in "+-" and a and s[a - 1].isalnum() and not s[a - 1].isdigit():
            v, a = v[1:], a + 1
        out += [s[i:a], "%%VAR%02d%%" % len(vals)]
        vals.append(v)
        i = b
    if not vals:
        return b""
    out.append(s[i:])
    return _p("".join(out).encode()) + struct.pack("<I", len(vals)) + b"".join(_p(v.encode()) for v in vals)


def _encode(r):
    norm = r.original.translate(_STRIP) if 3 < len(r.original) <= 300 else ""
    body = b"".join(_p(x.encode("utf-8", "surrogatepass")) for x in
                    (r.rec_type, "%08X" % r.fid if r.ext_id is None else r.ext_id, r.edid, r.field, r.original, r.translation))
    body += struct.pack("<IIBBI", 0, r.occ, r.state, 0xFF if r.script else 0, M)
    body += _p(r.info.encode()) + struct.pack("<I", _hash(r.original)) + _p(norm.encode("utf-8", "surrogatepass"))
    body += struct.pack("<I", _hash(norm)) + _p(b"" if r.rec_type == "SCPT" else _template(r.original)) + _p(_template(r.translation))
    return body + struct.pack("<I", r.category)


class EetFile:
    """Header and tail of an .eet. Rows are separate and remember their own bytes."""

    def __init__(self, game="", version=1, header=None, tail=b""):
        self.game, self.version, self.header, self.tail = game, version, header, tail


def _parse_fid(s):
    """MCM menu entries (type MCM_) hold a page name instead of a FormID: derive a stable number from it."""
    try:
        return int(s or "0", 16)
    except ValueError:
        return zlib.crc32(s.encode())


def read(path, is_tes3=False):
    """-> (EetFile, [Row]). is_tes3: the rows are Morrowind's. Files that EET4 exports from its databases do not name the
    game: there, a dialogue identifier longer than a FormID shows that it is Morrowind."""
    with open(path, "rb") as f:
        d = f.read()
    if d[:4] != b"EET_" or d[12:16] != b"GAME" or len(d) < 18:
        raise ValueError(T("e_not_file", ext=".eet"))
    n = struct.unpack_from("<H", d, 16)[0]
    o = 18 + n
    if d[o:o + 4] != b"LINE" or len(d) < o + 8:
        raise ValueError(T("e_damaged"))
    game = d[18:o].decode("utf-8", "replace")
    count = struct.unpack_from("<I", d, o + 4)[0]
    header, o = d[:o + 4], o + 8
    is_tes3 = is_tes3 or game == EET_GAME
    rows, seen = [], {}
    u32 = struct.Struct("<I").unpack_from
    try:
        for _ in range(count):
            length = u32(d, o)[0]
            end = o + 4 + length
            if end > len(d):
                raise ValueError
            p, fields = o + 4, []
            for k in range(6):
                q = u32(d, p)[0]
                if p + 4 + q > end:
                    raise ValueError
                fields.append(d[p + 4:p + 4 + q].decode("utf-8", "surrogatepass"))
                if k == 5:
                    translation_start = p
                p += 4 + q
            occ, state = u32(d, p + 4)[0], d[p + 8]
            q = u32(d, p + 14)[0]
            info = d[p + 18:p + 18 + q].decode("utf-8", "replace")
            if not game and not is_tes3 and fields[0] == "INFO" and len(fields[1]) > 8:
                return read(path, True)
            fid = from_stored(fields[0], fields[2], fields[1]) if is_tes3 else _parse_fid(fields[1])
            # here the EET4 number is not the order in the record, so the .sst index is counted
            is_ranked = fields[0] == "FACT" and fields[3] in ("MNAM", "FNAM") or fields[0] == "INNR" or \
                fields[0] == "INFO" and fields[3] == "NAM1"
            r = Row(fields[0], fid, fields[2], fields[3], occ, fields[4], fields[5], state,
                    idx=seen.get((fid, fields[3]), 0) if is_ranked else max(occ - 1, 0), info=info,
                    category=u32(d, end - 4)[0], raw=(d[o + 4:translation_start], d[p:end], fields[5], state),
                    ext_id=fields[1] if is_tes3 else None)
            if is_ranked:
                seen[fid, fields[3]] = r.idx + 1
            rows.append(r)
            o = end
    except (struct.error, ValueError, IndexError):
        raise ValueError(T("e_damaged")) from None
    return EetFile(game, u32(d, 4)[0], header, d[o:]), rows


def write(path, rows, file=None):
    """file: the EetFile the rows come from, when rewriting an existing .eet."""
    file = file or EetFile()
    header = file.header
    if header is None:
        g = file.game.encode()
        header = b"EET_" + struct.pack("<II", 1, 3) + b"GAME" + struct.pack("<H", len(g)) + g + b"LINE"
    out = [header, struct.pack("<I", len(rows))]
    for r in rows:
        if r.raw is None:
            out.append(_p(_encode(r)))
            continue
        head, tail, _, _ = r.raw
        t = r.translation.encode("utf-8", "surrogatepass")
        out.append(struct.pack("<I", len(head) + 4 + len(t) + len(tail)))
        out += [head, struct.pack("<I", len(t)), t, tail[:8], bytes((r.state,)), tail[9:]]
    out.append(file.tail)
    return b"".join(out) if path is None else write_safely(path, b"".join(out))


def write_safely(path, data):
    """Write a side file, then swap: an interruption never damages the existing file."""
    tmp = str(path) + ".partial"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
