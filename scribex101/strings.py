"""Texts of localized plugins: .strings, .dlstrings, .ilstrings, loose or inside a BA2 or BSA archive."""
import glob
import os
import struct

from .game_archives import read as read_archive
from .language import T

EXTENSIONS = ("strings", "dlstrings", "ilstrings")


def read_table(d, table):
    """-> {id: text bytes}"""
    if len(d) < 8:
        raise ValueError(T("e_damaged"))
    n = struct.unpack_from("<I", d, 0)[0]
    base = 8 + n * 8
    if base > len(d):
        raise ValueError(T("e_damaged"))
    out = {}
    for i in range(n):
        sid, o = struct.unpack_from("<II", d, 8 + i * 8)
        o += base
        if table == 0:
            out[sid] = d[o:d.index(b"\0", o)]
        else:
            length = struct.unpack_from("<I", d, o)[0]
            out[sid] = d[o + 4:o + 4 + length].split(b"\0")[0]
    return out


def write_table(texts, table):
    index, data, offsets, pos = [], [], {}, 0
    for sid, t in texts.items():
        if t not in offsets:  # identical texts are stored once
            b = t + b"\0"
            if table:
                b = struct.pack("<I", len(b)) + b
            offsets[t] = pos
            data.append(b)
            pos += len(b)
        index.append(struct.pack("<II", sid, offsets[t]))
    return struct.pack("<II", len(texts), pos) + b"".join(index) + b"".join(data)


def load(plugin, language):
    """-> {table: {id: bytes}} for the given language ({} if nothing is found)."""
    folder, base = os.path.dirname(plugin.path), os.path.splitext(plugin.name)[0].lower()
    wanted = {"%s_%s.%s" % (base, language, e): i for i, e in enumerate(EXTENSIONS)}
    out = {}
    for d in (os.path.join(folder, "Strings"), folder):
        if os.path.isdir(d):
            for name in os.listdir(d):
                i = wanted.get(name.lower())
                if i is not None and i not in out:
                    with open(os.path.join(d, name), "rb") as f:
                        out[i] = read_table(f.read(), i)
    if len(out) < 3:
        # the main plugins keep their texts in "... - Localization.ba2", "Skyrim - Patch.bsa" or "Skyrim - Interface.bsa"
        for a in sorted((x for e in ("ba2", "bsa") for x in glob.glob(os.path.join(glob.escape(folder), "*." + e))),
                        key=lambda a: [x not in os.path.basename(a).lower() for x in ("localization", base, "patch", "interface")]):
            for name, d in read_archive(a, lambda n: n.rsplit("/", 1)[-1] in wanted).items():
                out.setdefault(wanted[name.rsplit("/", 1)[-1]], read_table(d, wanted[name.rsplit("/", 1)[-1]]))
            if len(out) == 3:
                break
    return out


def by_id(tables, game):
    return {sid: (i, game.decode(t)) for i, table in tables.items() for sid, t in table.items()}
