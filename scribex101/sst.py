"""The xTranslator .sst format: reads versions 1-8, writes version 8."""
import struct

from .eet import write_safely
from .language import T
from .row import EMPTY, SUSPECT, TRANSLATED, VALIDATED, Row, hash_without_edid
from .tes3_ids import SST_LABEL

BIT_TRANSLATED, BIT_LOCKED, BIT_PARTIAL, BIT_VALIDATED, BIT_OLD, BIT_PENDING = 1, 2, 4, 8, 64, 128


class SstFile:
    def __init__(self, version=8, masters=(), labels=()):
        self.version, self.masters, self.labels = version, list(masters), list(labels)


def read(path):
    """-> (SstFile, [Row]). Partial entries become suspect, translated ones translated: .sst has no "validated"."""
    with open(path, "rb") as f:
        d = f.read()
    v = d[3] - 0x31 if d[:3] == b"SSU" and len(d) > 3 else 0
    if not 1 <= v <= 8:
        raise ValueError(T("e_not_file", ext=".sst"))
    o = 4

    def num(fmt):
        nonlocal o
        x = struct.unpack_from("<" + fmt, d, o)[0]
        o += struct.calcsize("<" + fmt)
        return x

    def text():
        nonlocal o
        n = num("i")
        if n < 0 or n % 2 or o + n > len(d):
            raise ValueError
        o += n
        return d[o - n:o].decode("utf-16-le", "surrogatepass")

    rows = []
    file = SstFile(v)
    try:
        if v > 3:
            num("B")
        if v > 7:
            file.masters = [text() for _ in range(num("i"))]
        if v > 6:
            file.labels = [(num("i"), text()) for _ in range(num("i"))]
        while o < len(d):
            r = Row("", 0, "", "", 1, "")
            r.table = num("B")
            if v > 1:
                r.sid, r.fid = num("i") & 0xFFFFFFFF, num("I")
                if SST_LABEL in file.labels:
                    r.fid, r.sid = r.sid << 32 | r.fid, 0
                    r.ext_id = "@%016X" % r.fid
            if v > 4:
                r.rec_type = num("4s").rstrip(b"\0").decode("latin-1")
            if v > 1:
                r.field = num("4s").rstrip(b"\0").decode("latin-1")
            if v > 2:
                r.idx = num("H")
            if v > 3:
                r.idx_max, r.hash = num("H"), num("I")
            if v > 5:
                r.collab = num("B")
            bits = num("B")
            r.occ = r.idx + 1
            r.original, r.translation = text(), text()
            if v < 4:
                bits &= ~(2 | 16 | 32)
            if bits & BIT_PENDING:
                r.translation, r.state = "", EMPTY
            elif bits & BIT_PARTIAL:
                r.state = SUSPECT
            else:
                r.state = TRANSLATED if r.translation else EMPTY
            r.bits = bits, r.translation, r.state
            rows.append(r)
    except (struct.error, ValueError):
        raise ValueError(T("e_damaged")) from None
    return file, rows


def write(path, rows, file=None):
    """Writes only the translated rows, like xTranslator. Returns how many."""
    file = file or SstFile()
    if any(r.ext_id is not None for r in rows) and SST_LABEL not in file.labels:
        file.labels.append(SST_LABEL)

    def t(s):
        b = s.encode("utf-16-le", "surrogatepass")
        return struct.pack("<i", len(b)) + b

    out = [b"SSU9\0", struct.pack("<i", len(file.masters)), *map(t, file.masters),
           struct.pack("<i", len(file.labels)), *(struct.pack("<i", i) + t(s) for i, s in file.labels)]
    n = 0
    for r in rows:
        if r.script or r.menu or not r.translation or r.state == EMPTY or r.field == "SCDA" or r.rec_type == "TES4":
            continue
        untouched = r.bits and r.bits[1:] == (r.translation, r.state)
        out.append(struct.pack("<BII4s4sHHIBB", r.table, r.sid or r.fid >> 32, r.fid & 0xFFFFFFFF, r.rec_type.encode("latin-1"),
                               r.field.encode("latin-1"), r.idx, r.idx_max,
                               r.hash if r.bits else r.hash or hash_without_edid(r.fid), r.collab,
                               r.bits[0] if untouched else BIT_TRANSLATED if r.state in (TRANSLATED, VALIDATED) else BIT_PARTIAL))
        out += [t(r.original), t(r.translation)]
        n += 1
    write_safely(path, b"".join(out))
    return n
