"""The XML files used by EET4 and xTranslator to exchange translations, written and read back.

xTranslator: root SSTXMLRessources, one String element per text, record identified by EDID.
EET4: one ESP element per text, record identified by FormID; xTranslator can import this one too.
"""
import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from .eet import write_safely
from .language import T
from .row import EMPTY, SUSPECT, TRANSLATED, VALIDATED, hash_edid, hash_without_edid
from .tes3_ids import from_stored

XT, EET = "SSTXMLRessources", "DocumentElement"
_FORBIDDEN = re.compile("[\0-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")  # not allowed in XML 1.0
_FAKE_EDID = re.compile(r"\[([0-9A-Fa-f]{8})\]")


def _plain(s):
    return _FORBIDDEN.sub("", s.replace("\r\n", "\n").replace("\r", "\n"))


def _escape(s):
    return escape(_plain(s))


def xml_kind(path):
    """XT, EET or "": whose XML this is. A FOMOD or any other XML gives ""."""
    try:
        with open(path, "rb") as f:
            for _, e in ET.iterparse(f, ("start",)):
                if e.tag in (XT, "ESP", "BDD"):
                    return XT if e.tag == XT else EET
                if e.tag in ("config", "fomod", "String"):
                    break
    except (OSError, ET.ParseError, ValueError, LookupError):
        pass
    return ""


def _edid(r):
    """The record's own EDID; without it, the FormID in brackets like xTranslator does. It may be missing with an .sst alone."""
    if r.ext_id is not None:
        return r.edid if r.ext_id == "" else r.ext_id if hash_edid(r.ext_id) == r.hash else ""
    if r.edid and hash_edid(r.edid) == r.hash:
        return r.edid
    if r.hash in (0, hash_without_edid(r.fid)):
        return "[%08X]" % (r.fid & 0xFFFFFF | 0x01000000 if r.fid >> 24 else r.fid)
    return ""


def write(path, rows, kind, name="", languages=("english", "italian")):
    """Writes only the translated rows. Returns how many."""
    out, n = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<%s>\n' % kind], 0
    if kind == XT:
        out.append("  <Params>\n    <Addon>%s</Addon>\n    <Source>%s</Source>\n    <Dest>%s</Dest>\n    <Version>2</Version>\n"
                   "  </Params>\n  <Content>\n" % (_escape(name), *map(_escape, languages)))
    for r in rows:
        if r.script or r.menu or not r.translation or r.state == EMPTY or r.field == "SCDA" or r.rec_type == "TES4":
            continue
        n += 1
        if kind == XT:
            out.append('    <String List="%d"%s%s>\n      <EDID>%s</EDID>\n      <REC%s>%s:%s</REC>\n      <Source>%s</Source>\n'
                       '      <Dest>%s</Dest>\n    </String>\n' % (
                           r.table, ' sID="%06X"' % r.sid if r.sid else "",
                           "" if r.state in (TRANSLATED, VALIDATED) else ' Partial="1"', _escape(_edid(r)),
                           ' id="%d" idMax="%d"' % (r.idx, r.idx_max) if r.idx_max else "", _escape(r.rec_type), _escape(r.field),
                           _escape(r.original), _escape(r.translation)))
        else:
            # the same twelve columns, in the same order, as the XML saved by EET4: if one is missing, it loads nothing
            out.append("  <ESP>\n    <GRUP>%s</GRUP>\n    <ID>%s</ID>\n    <EDID>%s</EDID>\n    <CHAMP>%s</CHAMP>\n"
                       "    <ORIGINAL>%s</ORIGINAL>\n    <TRADUIT>%s</TRADUIT>\n    <PERSO />\n    <INDEX>%d</INDEX>\n"
                       "    <STATUS>%d</STATUS>\n    <IDSTEXTE>%d</IDSTEXTE>\n    <COMMENTAIRE />\n    <ICON>-1</ICON>\n  </ESP>\n"
                       % (_escape(r.rec_type), "%08X" % r.fid if r.ext_id is None else _escape(r.ext_id), _escape(r.edid),
                          _escape(r.field), _escape(r.original), _escape(r.translation),
                          r.occ, r.state, r.sid or -1))
    out.append(("  </Content>\n" if kind == XT else "") + "</%s>\n" % kind)
    write_safely(path, "".join(out).encode("utf-8"))
    return n


def _entries(path, is_tes3=False):
    """(record, field, original, translation, state); record: EDID hash for xTranslator, FormID for EET4."""
    def t(e, k):
        return _plain(e.findtext(k) or "")
    try:
        with open(path, "rb") as f:
            for _, e in ET.iterparse(f):
                if e.tag == "String":
                    m = _FAKE_EDID.fullmatch(t(e, "EDID"))
                    h = hash_without_edid(int(m[1], 16)) if m else hash_edid(t(e, "EDID")) if t(e, "EDID") else None
                    if e.get("Partial") == "2" and t(e, "Source") == t(e, "Dest"):
                        e.clear()  # locked by the translator: left as is, not a translation
                        continue
                    state = SUSPECT if e.get("Partial") == "1" else TRANSLATED
                    yield h, t(e, "REC")[5:].strip(), t(e, "Source"), t(e, "Dest"), state
                elif e.tag in ("ESP", "BDD"):
                    s = t(e, "STATUS").strip()
                    s = int(s) if re.fullmatch(r"-?\d+", s) else TRANSLATED
                    try:
                        fid = from_stored(t(e, "GRUP").strip(), t(e, "EDID"), t(e, "ID").strip()) if is_tes3 else \
                            int(t(e, "ID").strip() or "0", 16)
                    except ValueError:
                        fid = None
                    yield fid, t(e, "CHAMP").strip(), t(e, "ORIGINAL"), t(e, "TRADUIT"), \
                        EMPTY if s == 0 else VALIDATED if s in (98, 99) else s if 0 < s < 98 else TRANSLATED
                else:
                    continue
                e.clear()
    except (ET.ParseError, LookupError):
        raise ValueError(T("e_damaged")) from None


def read_for(path, rows, kind, fid):
    """[(row, translation, state)] for the given rows: same record and text, then same text only (never "validated").

    fid: the function that makes two FormIDs comparable."""
    same_record, by_text = {}, {}
    for rec, field, o, t, state in _entries(path, any(r.ext_id is not None for r in rows)):
        if t and state != EMPTY:
            if rec is not None:
                same_record.setdefault((fid(rec) if kind == EET else rec, field, o), (t, state))
            by_text.setdefault(o, (t, TRANSLATED))
    out = []
    for r in rows:
        if r.script or r.menu or r.field == "SCDA":
            continue
        o = _plain(r.original)
        v = same_record.get((fid(r.fid) if kind == EET else r.hash, r.field, o)) or by_text.get(o)
        if v:
            out.append((r, v[0].replace("\n", "\r\n") if "\r\n" in r.original else v[0], v[1]))
    return out
