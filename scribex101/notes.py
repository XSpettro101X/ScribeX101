"""Data that translation files cannot hold: row origins, glossary, and which mod each saved file belongs to.

One file per mod and language pair, named after the mod, so it is valid across .eet, .sst and new versions.
"""
import json
import os
import re
import zlib

from .eet import write_safely
from .language import MOD_LANGUAGES
from .tes3_ids import is_synthetic
from .text_files import L10N_SUFFIX

_GENERIC = ("config", "settings", "keybinds", "moduleconfig", "info")  # MCM and FOMOD: the mod name is in the folder


def _base_name(p):
    if p.plugin and hasattr(p.plugin, "base_name"):
        return p.plugin.base_name
    base, ext = os.path.splitext(p.plugin.name if p.plugin else p.name)
    if not p.plugin:
        base = re.sub(r"_[0-9a-f]{8}$" if ext.lower() == ".eet" else r"_[a-z]+_[a-z]+$" if ext.lower() == ".sst" else r"$^", "", base,
                      flags=re.I)
    return base


def path(folder, kind, p):
    return os.path.join(folder, kind, "%s.%s-%s.json" % (_base_name(p).lower(), *p.languages))


def mod_name(p):
    """Folder name of a mod: "Mod.esp" and "Mod_en.txt" share it."""
    base = _base_name(p)
    if base.endswith(L10N_SUFFIX):
        return base[:-len(L10N_SUFFIX)].rstrip(" .") or "mod"
    if p.plugin and base.lower() in _GENERIC:
        d = os.path.dirname(os.path.abspath(p.plugin.path))
        if os.path.basename(d).lower() == "fomod":
            d = os.path.dirname(d)
        base = os.path.basename(d) or base
    elif p.plugin and p.plugin.name.lower().endswith(".txt"):
        a, _, suffix = base.rpartition("_")
        if a and suffix.lower() in {x for k, v in MOD_LANGUAGES.items() for x in (k, v[2])}:
            base = a
    return base.rstrip(" .") or "mod"


def _read(f, expected):
    try:
        with open(f, encoding="utf-8") as h:
            x = json.load(h)
        return x if isinstance(x, expected) else expected()
    except (OSError, ValueError):
        return expected()


def _write(f, x):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    write_safely(f, json.dumps(x, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "surrogatepass"))


def _row_key(r):
    fid = r.fid if is_synthetic(r.fid) else r.fid & 0xFFFFFF | (0x01000000 if r.fid >> 24 else 0)
    return "%X:%s:%d" % (fid, r.field, r.idx)


def _signature(r):
    return zlib.crc32(("%s\0%s" % (r.original, r.translation)).encode("utf-8", "surrogatepass"))


def write_origins(f, rows):
    x = {_row_key(r): [_signature(r), r.origin] for r in rows if r.origin and r.translation}
    if x or os.path.exists(f):
        _write(f, x)


def read_origins(f, rows):
    """Restores the origin of unchanged rows; if another program changed the text, the origin no longer applies."""
    x = _read(f, dict)
    for r in rows if x else ():
        v = x.get(_row_key(r))
        if r.translation and isinstance(v, list) and len(v) == 2 and v[0] == _signature(r):
            r.origin = str(v[1])


def _normalized(f):
    return os.path.normcase(os.path.abspath(f))


def _crc(f):
    with open(f, "rb") as h:
        return zlib.crc32(h.read()) & 0xFFFFFFFF


def remember_mod(f, translation, plugin):
    """Records which mod a saved translation belongs to. Only files that still exist are kept."""
    x = {k: v for k, v in _read(f, dict).items() if os.path.isfile(k)}
    x[_normalized(translation)] = [os.path.abspath(plugin.path), plugin.crc]
    _write(f, x)


def _links(f):
    return {k: v for k, v in _read(f, dict).items() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)}


def mod_of(f, translation):
    """The mod of that translation, if it still exists and has not changed."""
    v = _links(f).get(_normalized(translation))
    try:
        return v[0] if v and _crc(v[0]) == v[1] else None
    except OSError:
        return None


def translations_of(f, plugin):
    """Saved translations of that mod, most recent first: same path, or same name and content."""
    out, crc = [], None
    for k, (mod_path, old_crc) in _links(f).items():
        if not os.path.isfile(k):
            continue
        matches = _normalized(mod_path) == _normalized(plugin)
        if not matches and os.path.basename(mod_path).lower() == os.path.basename(plugin).lower():
            crc = _crc(plugin) if crc is None else crc
            matches = crc == old_crc
        if matches:
            out.append(k)
    return sorted(out, key=os.path.getmtime, reverse=True)


def read_glossary(f):
    return [(str(v[0]), str(v[1])) for v in _read(f, list) if isinstance(v, list) and len(v) == 2]


def write_glossary(f, entries):
    if entries or os.path.exists(f):
        _write(f, [list(v) for v in entries])
