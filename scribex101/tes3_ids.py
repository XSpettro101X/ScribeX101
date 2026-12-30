"""Row identity for Morrowind (TES3), whose records have no FormID. No imports from the package: the file formats use it too.

A record is known by its type and its id (NAME, or INDX for MGEF and SKIL); a dialogue response by its topic and its INAM.
Row.fid holds a 64-bit hash of those, so it does not depend on the other records of the file. Bit 63 is always set: a value
above 32 bits is never a real FormID.
Row.ext_id holds what EET4 writes in the FormID column of a Morrowind .eet: the INAM of a response, "" for anything else.
Records that repeat an identity already used in the same file get "#2", "#3"... after it.
"""
import hashlib

EET_GAME = "Morrowind"
# .sst rows have only 32 bits for the FormID; the upper half goes in the string id, unused here, and this label says so
SST_LABEL = (0x33534554, "ScribeX101:TES3")


def make_id(rec_type, name, ext=""):
    """Ids are case-insensitive in the game."""
    key = "\0".join((rec_type, name.casefold(), ext.casefold())).encode("utf-8", "surrogatepass")
    return int.from_bytes(hashlib.blake2b(key, digest_size=8).digest(), "big") | 1 << 63


def from_stored(rec_type, name, stored):
    """The id of a row from the three texts a .eet has. "@" + hex: a row that came from a .sst opened without its plugin."""
    if stored[:1] == "@":
        try:
            return int(stored[1:], 16) | 1 << 63
        except ValueError:
            pass
    return make_id(rec_type, name, stored)


def is_synthetic(fid):
    return fid >> 32 != 0


class Assigner:
    """Gives each record of one file its (id, ext_id). A repeated identity, or a hash collision, takes the next "#n"."""

    def __init__(self):
        self._used = set()

    def take(self, rec_type, name, ext=""):
        out, n = ext, 1
        while (fid := make_id(rec_type, name, out)) in self._used:
            n += 1
            out = "%s#%d" % (ext, n)
        self._used.add(fid)
        return fid, out
