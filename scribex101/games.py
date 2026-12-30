"""What changes from game to game: which fields hold text, encoding, headers.

New Vegas and Fallout 4 fields come from .eet files made by EET4; those of Skyrim, Starfield and
Fallout 76 from the xTranslator definitions (Data/<game>/_recorddefs.txt, MPL-2.0); for Oblivion and Morrowind see
tes_fields.py.
"""
import struct

from .language import MOD_LANGUAGES, T
from .tes_fields import MORROWIND, OBLIVION

SCRIPT_FIELDS = {"SCTX"}  # script source: shown, not translated


def _t(text):
    """"TYPE:FIELD,FIELD TYPE:FIELD" -> {type: {fields}}"""
    out = {}
    for part in text.split():
        rec_type, fields = part.split(":")
        out.setdefault(rec_type, set()).update(fields.split(","))
    return out


FNV = _t("""TES4:CNAM,SNAM FACT:FULL,MNAM,FNAM EYES:FULL RACE:FULL MGEF:FULL SCPT:SCTX ENCH:FULL SPEL:FULL
 ACTI:FULL,XATO TERM:FULL,DESC,ITXT,RNAM,SCTX ARMO:FULL BOOK:FULL,DESC CONT:FULL DOOR:FULL MISC:FULL FURN:FULL
 WEAP:FULL NPC_:FULL CREA:FULL KEYM:FULL ALCH:FULL NOTE:FULL,TNAM DIAL:FULL,TDUM INFO:NAM1,SCTX,RNAM
 QUST:FULL,CNAM,SCTX,NNAM PERK:FULL,DESC,EPF2 MESG:DESC,FULL,ITXT CELL:FULL WRLD:FULL REFR:FULL,XATO
 AMMO:FULL,ONAM LIGH:FULL IMOD:FULL,DESC CHAL:FULL,DESC LSCR:DESC CLAS:FULL,DESC HAIR:FULL CCRD:FULL CMNY:FULL
 CSNO:FULL RCPE:FULL RCCT:FULL REPU:FULL AVIF:FULL,DESC ACHR:FULL ACRE:FULL BPTD:BPTN PROJ:FULL EXPL:FULL
 AMEF:FULL ARMA:FULL TACT:FULL""")

FO4 = _t("""TES4:CNAM,SNAM KYWD:FULL CMPO:FULL FACT:FULL,MNAM,FNAM RACE:FULL,DESC,TTGP,MPPN,FMRN MGEF:FULL,DNAM
 ENCH:FULL SPEL:FULL,DESC ACTI:FULL,ATTX ARMO:FULL,DESC BOOK:FULL,DESC CONT:FULL DOOR:FULL,ONAM,CNAM LIGH:FULL
 MISC:FULL STAT:FULL SCOL:FULL MSTT:FULL FLOR:FULL,ATTX FURN:FULL,ATTX WEAP:FULL,DESC AMMO:FULL,DESC,ONAM
 NPC_:FULL,SHRT KEYM:FULL ALCH:FULL,DESC,DNAM NOTE:FULL PROJ:FULL HAZD:FULL
 TERM:FULL,ITXT,UNAM,WNAM,BTXT,RNAM,NAM0 LVLI:ONAM CELL:FULL WRLD:FULL QUST:FULL,CNAM,NNAM INFO:NAM1,RNAM
 DIAL:FULL WATR:FULL FLST:FULL PERK:FULL,DESC,EPF2 AVIF:FULL,DESC,ANAM LCTN:FULL MESG:FULL,DESC,ITXT,NNAM
 SNCT:FULL COBJ:DESC OMOD:FULL,DESC REFR:FULL INNR:WNAM LSCR:DESC BPTD:BPTN REGN:RDMP GMST:DATA HDPT:FULL TACT:FULL
 CLAS:FULL,DESC CLFM:FULL EXPL:FULL""")

# "*" = in any record type
_SKY = """*:FULL,DESC TES4:CNAM,SNAM MGEF:DNAM INFO:NAM1,RNAM NPC_:SHRT QUST:CNAM,NNAM BOOK:CNAM WOOP:TNAM MESG:ITXT
 REGN:RDMP ACTI:RNAM FLOR:RNAM BPTD:BPTN FACT:MNAM,FNAM GMST:DATA PERK:EPFD,EPF2 """
SKYRIM = _t(_SKY)
_F76 = _SKY + """*:ATTX MESG:NNAM AMMO:ONAM LVLI:ONAM AVIF:ANAM INNR:WNAM RACE:FMRN,TTGP,MPPN,SNAM
 TERM:BTXT,ITXT,RNAM,UNAM,WNAM,NAM0 ALCH:DNAM DOOR:ONAM ENTM:NNAM COBJ:HNAM CNCY:SNAM LVLN:ONAM COEN:NNAM LSCR:LSST """
FO76 = _t(_F76 + """DOOR:CNAM QUST:NAM1,PEWR,QRWT,PBLT,PBRT CHAL:MNAM LOUT:NAM0 QMDL:QMOT EMOT:ACTV PLYT:ANAM,BNAM
 CMPT:ANAM REFR:VNAM RACE:CMDN PGTR:NAM1,NAM2,NAM3""")
STARFIELD = _t(_F76 + """TMLM:BTXT,UNAM,ITXT,INAM,ISTX NPC_:LNAM GBFM:HULL QUST:QMDP,QMDT,QMDS,QMSU BOOK:ENAM,FNAM
 WEAP:WABB REFR:UNAM RACE:FDSL IRES:NNAM MISC:NNAM GPOF:VOVS,RESN,NNAM,DNAM GPOG:NNAM""")


class Game:
    """A game with a language pair: read in the first, written in the second."""

    def __init__(self, id, name, fields, utf8, eet_name, tested, languages=("en", "it")):
        self.id, self.name, self.fields, self.utf8 = id, name, fields, utf8
        self.eet_name, self.tested, self.languages = eet_name, tested, languages

    def with_languages(self, languages):
        return Game(self.id, self.name, self.fields, self.utf8, self.eet_name, self.tested, tuple(languages))

    @property
    def suffixes(self):
        """Both languages as spelled in the game's file names: ("en", "it") or ("english", "italian")."""
        return tuple(self._suffix(l) for l in self.languages)

    def _suffix(self, l):
        if self.id in ("skyrim", "sse"):
            return MOD_LANGUAGES[l][2]
        return "cn" if self.id in ("fo4", "fnv") and l.startswith("zh") else l

    def fields_of(self, rec_type):
        if rec_type == "TES4" or "*" not in self.fields:
            return self.fields.get(rec_type, frozenset())
        if rec_type in ("IMAD",):
            return frozenset()
        return self.fields["*"] | self.fields.get(rec_type, frozenset())

    def decode(self, b):
        cp = MOD_LANGUAGES[self.languages[0]][1]
        if self.utf8 or cp == "utf-8":
            try:
                return b.decode("utf-8")
            except UnicodeDecodeError:
                cp = "cp1252" if cp == "utf-8" else cp
        try:
            return b.decode(cp)
        except UnicodeDecodeError:  # a few bytes are undefined in the code page: they must not make opening fail
            return "".join(bytes((c,)).decode(cp, "ignore") or chr(c) for c in b)

    def encode_text(self, s):
        """Raises UnicodeEncodeError if the game cannot store a character."""
        cp = "utf-8" if self.utf8 else MOD_LANGUAGES[self.languages[1]][1]
        try:
            return s.encode(cp)
        except UnicodeEncodeError:
            if cp == "utf-8":
                raise
            return b"".join(bytes((ord(c),)) if ord(c) < 256 and not bytes((ord(c),)).decode(cp, "ignore")
                            else c.encode(cp) for c in s)

    def can_encode(self, s):
        try:
            self.encode_text(s)
            return True
        except UnicodeEncodeError:
            return False


GAMES = {g.id: g for g in (
    Game("fnv", "Fallout: New Vegas / Fallout 3", FNV, False, "Fallout New Vegas", True),
    Game("fo4", "Fallout 4", FO4, True, "Fallout 4", True),
    Game("skyrim", "Skyrim", SKYRIM, False, "Skyrim", True),
    Game("sse", "Skyrim Special Edition", SKYRIM, True, "Skyrim Special Edition", True),
    Game("fo76", "Fallout 76", FO76, True, "Fallout 76", False),
    Game("starfield", "Starfield", STARFIELD, True, "Starfield", True),
    Game("oblivion", "Oblivion", _t(OBLIVION), False, "Oblivion", False),
    Game("morrowind", "Morrowind", _t(MORROWIND), False, "Morrowind", False),
)}


def detect(header, masters=(), name=""):
    """The game of a plugin, from its first 24 bytes. Raises ValueError if unsupported."""
    if header[:4] == b"TES3":
        return GAMES["morrowind"]  # opened by tes3.Tes3Plugin, not by plugin.Plugin
    if header[:4] != b"TES4":
        raise ValueError(T("e_not_plugin"))
    if header[20:24] == b"HEDR":  # only Oblivion has 20-byte headers: later games have the form version here
        return GAMES["oblivion"]
    v = struct.unpack_from("<H", header, 20)[0]
    m = {x.lower() for x in masters} | {name.lower()}
    for names, gid in (({"falloutnv.esm", "fallout3.esm"}, "fnv"), ({"fallout4.esm"}, "fo4"),
                       ({"starfield.esm"}, "starfield"), ({"seventysix.esm"}, "fo76")):
        if names & m:
            return GAMES[gid]
    for lo, hi, gid in ((0, 39, "fnv"), (40, 43, "skyrim"), (44, 44, "sse"), (131, 131, "fo4"),
                        (182, 230, "fo76"), (552, 600, "starfield")):
        if lo <= v <= hi:
            return GAMES[gid]
    raise ValueError(T("e_version", n=v))
