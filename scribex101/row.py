"""The row shared by both translation formats, and its states."""
import dataclasses

from .language import T

EMPTY, SUSPECT, TRANSLATED, VALIDATED, SCRIPT = 0x00, 0x01, 0x5A, 0x63, 0xFF
# The other codes are written by EET4 (checked against EET4 4.35).
STATE_NAMES = {EMPTY: "st_empty", SUSPECT: "st_suspect", 10: "st_own", 20: "st_loaded", 50: "st_auto", 52: "st_same",
               70: "st_web", 80: "st_near", 98: "st_twin", TRANSLATED: "st_translated", VALIDATED: "st_validated", SCRIPT: "st_script"}


def state_name(s):
    return T(STATE_NAMES[s]) if s in STATE_NAMES else T("st_other", n=s)


# Where a translation comes from. "db:Name" is a database, "file:Name" an imported file.
ORIGINS = {"hand": "or_hand", "mod": "sug_mod", "before": "sug_before", "rule": "a_by_rule", "pattern": "a_by_pattern",
           "glossary": "gl_name", "site": "or_site", "assistant": "or_assistant", "original": "st_same", "db:": "my_terms"}


def origin_name(f):
    return T(ORIGINS[f]) if f in ORIGINS else "DeepL" if f == "deepl" else f.partition(":")[2] or f


def hash_edid(s):
    """FNV-1a on the low byte, like StringHash in xTranslator."""
    h = 2166136261
    for c in s:
        h = ((h ^ (ord(c) & 0xFF)) * 16777619) & 0xFFFFFFFF
    return h


def hash_without_edid(fid):
    if fid >> 24:
        fid = fid & 0xFFFFFF | 0x01000000
    return hash_edid("[%08X]" % fid)


@dataclasses.dataclass
class Row:
    rec_type: str
    fid: int
    edid: str
    field: str
    occ: int  # as in .eet: from 1, or the rank in FACT
    original: str
    translation: str = ""
    state: int = EMPTY
    idx: int = 0  # as in .sst: from 0, always the order in the record
    idx_max: int = 0
    table: int = 0  # 0 strings, 1 dlstrings, 2 ilstrings
    sid: int = 0  # string number, only in localized plugins
    hash: int = 0  # hash of the record's own EDID
    info: str = ""
    category: int = 0xFFFFFFFF
    collab: int = 0
    bits: object = dataclasses.field(default=None, repr=False)  # (state bits, translation, state) of the .sst entry it comes from
    raw: object = dataclasses.field(default=None, repr=False)  # bytes of the .eet row it comes from
    origin: str = ""  # see ORIGINS
    ext_id: object = None  # Morrowind only (None elsewhere): see tes3_ids.py

    @property
    def key(self):
        return self.fid, self.field, self.occ

    @property
    def id_text(self):
        """The record's id as shown: Morrowind has no FormID."""
        return "%08X" % self.fid if self.ext_id is None else self.ext_id or self.edid

    @property
    def is_name(self):
        return self.field == "FULL" or self.field == "FNAM" and self.ext_id is not None

    @property
    def menu(self):
        """MCM menu entry that EET4 keeps in the .eet: it belongs to a separate file, not to the plugin."""
        return self.rec_type == "MCM_"

    @property
    def script(self):
        """Script source or header: shown, never translated. EET4 sometimes leaves it as empty."""
        return self.state == SCRIPT or self.field == "SCTX"
